"""Lo que la ventana necesita para dibujar en vivo: por dónde va cada canción durante un cambio y la onda de sus instrumentos.

Dónde va cada una: las técnicas cuentan beats, así que con el beat donde sale A, el beat donde entra B y el punto donde B sigue sola
se rearma la rejilla. No es la rejilla exacta con la que se armó el audio (esa no se guarda): entre los puntos conocidos, los cambios
graduales de tempo se aproximan y lo que sobra se reparte parejo. Si una pista da vueltas o repite compases, se sigue a la canción
como si no los repitiera: la voz, que es lo que más se reconoce, siempre va así.
"""

from __future__ import annotations

import base64
import os
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto.analisis.capas import CAPAS
from dj_auto.motor.estirar import FS

PASO_S = 0.02           # segundos de cada punto de la onda
_PASO = int(PASO_S * FS)
_VERSION = 1
_CERCA = 0.02 * FS      # dos marcas a menos que esto son la misma


# --- Por dónde va cada canción ---


class Mapa:
    """Muestras del cambio y a qué muestra de la canción corresponden. Fuera de lo conocido sigue a velocidad normal."""

    def __init__(self, x, y):
        self.x, self.y = np.asarray(x, float), np.asarray(y, float)

    def en(self, x: float) -> float:
        if x <= self.x[0]:
            return float(self.y[0] + x - self.x[0])
        if x >= self.x[-1]:
            return float(self.y[-1] + x - self.x[-1])
        return float(np.interp(x, self.x, self.y))

    def velocidad(self, x: float) -> float:
        """Segundos de canción por segundo que pasa, en el medio segundo de alrededor."""
        d = FS / 4
        return (self.en(x + d) - self.en(x - d)) / (2 * d)


def _muestra(h: dict, k) -> np.ndarray:
    """Muestra del beat `k`; fuera de la canción se cuenta al tempo del borde."""
    t, k = np.asarray(h["tiempos"], float) * FS, np.asarray(k, float)
    antes, despues = float(np.median(np.diff(t[:9]))), float(np.median(np.diff(t[-9:])))
    return np.interp(k, np.arange(len(t)), t) + np.minimum(0, k) * antes + np.maximum(0, k - len(t) + 1) * despues


def _resolver(f, pide: float, bajo: float, alto: float) -> float:
    """El valor con que `f`, que crece, da lo que se pide."""
    for _ in range(40):
        medio = (bajo + alto) / 2
        bajo, alto = (medio, alto) if f(medio) < pide else (bajo, medio)
    return (bajo + alto) / 2


def _rejilla(a: dict, b: dict, ka: int, kb: int, largo: int, paso, motor: dict) -> tuple[np.ndarray, np.ndarray, str]:
    """Beats de A, dónde cae cada uno en el cambio y cómo va el tempo: "fijo" si manda el de A, "junto" si A cambió antes para
    encontrarse con B, o "viaja" si pasa del de A al de B durante el puente."""
    antes, cola, origen, ini, ent = min(ka, motor["antes_beats"]), 16, paso.origen, paso.candidata.medidas["inicio"], paso.candidata.medidas["entrada"]
    q = np.arange(ka - antes, ka + largo + cola + 1)
    propia = _muestra(a, q) - origen
    if any(abs(propia[antes + o] - ent) < _CERCA for o in {0, largo // 2, largo}):
        return q, propia, "fijo"
    pasos, x0 = np.diff(propia), float(propia[antes])
    tempo = "junto" if abs(ini - x0) > 2 else "viaja"
    if tempo == "junto":                   # A ya cambió de tempo antes del puente, para encontrarse con B
        rampa = np.clip((np.arange(antes) - (antes - motor["acercar_beats"]) + 1) / motor["acercar_beats"], 0, 1)
        factor = 1 / _resolver(lambda v: float((pasos[:antes] * v ** rampa).sum()), ini - propia[0], 0.7, 1.4)
        pasos[:antes] /= factor ** rampa
        pasos[antes:] /= factor
    else:                                  # va del tempo de A al que lleva B cuando queda al frente
        pa = float(np.mean(np.diff(_muestra(a, np.arange(ka - 8, ka + 9)))))
        fin = _llegada(b, kb, paso.union - ent, paso.sigue, motor["rampa_beats"])[0]
        n = (np.arange(len(pasos) - antes) + 0.5) / largo
        ruta = lambda p: pa * (fin / pa) ** np.minimum(1, n) ** p
        suma = lambda p: float(ruta(np.exp(p))[:largo].sum())
        signo = 1 if fin < pa else -1      # con el exponente más alto tarda más en llegar a ese tempo
        pasos[antes:] = ruta(np.exp(_resolver(lambda p: signo * suma(p), signo * (ent - x0), -3, 3)))
    x = propia[0] + np.concatenate([[0.0], np.cumsum(pasos)])
    # Lo que falte para llegar justo a la entrada se reparte en el puente
    n = np.clip((np.arange(len(x)) - antes) / largo, 0, 1)
    return q, x + n * (ent - x[antes + largo]), tempo


def _llegada(b: dict, kb: int, dura: float, sigue: int, rampa: int) -> tuple[float, np.ndarray]:
    """Muestras por beat con que B queda al frente, y las de cada beat hasta llegar a su tempo, si desde ahí hasta `sigue` pasaron `dura` muestras."""
    n = max(2, int(np.searchsorted(np.asarray(b["tiempos"]) * FS, sigue)) - kb + 2)
    y, falta = _muestra(b, np.arange(kb, kb + n + 1)), np.clip(1 - (np.arange(n) + 1) / rampa, 0, 1)
    salen = lambda v: np.concatenate([[0.0], np.cumsum(np.diff(y) * v ** falta)])
    v = _resolver(lambda v: float(np.interp(sigue, y, salen(v))), dura, 0.7, 1.4)
    return float(np.mean(np.diff(_muestra(b, np.arange(kb - 8, kb + 9))))) * v, np.diff(salen(v))


def _mapa_b(b: dict, x: np.ndarray, ancla: int, kb: int, union: int, sigue: int, rampa: int, tempo: str) -> tuple[Mapa, float]:
    """B con su beat `kb` en `x[ancla]`: sigue la rejilla de A un rato y vuelve a su tempo. También, cuántas muestras no cuadran con el final conocido."""
    n = int(np.searchsorted(np.asarray(b["tiempos"]) * FS, sigue)) - kb + 2
    if n < 2 or union <= x[ancla]:
        return Mapa([union], [sigue]), abs(union - sigue + float(_muestra(b, kb)) - x[ancla])
    propios, y = np.diff(_muestra(b, np.arange(kb, kb + n + 1))), _muestra(b, np.arange(kb, kb + n + 1))
    mejor = None
    for juntas in [-1] if tempo == "viaja" else [None, *range(0, min(len(x) - 1 - ancla, n) + 1)]:     # None: a su tempo desde el principio; -1: llega a él desde el que cuadre
        if juntas is None:
            pasos = propios
        elif juntas < 0:
            pasos = _llegada(b, kb, union - x[ancla], sigue, rampa)[1][:n]
        else:
            paso = float(x[ancla + juntas] - x[max(0, ancla + juntas - 16)]) / (ancla + juntas - max(0, ancla + juntas - 16))
            sube = np.clip((np.arange(n - juntas) + 1) / rampa, 0, 1)
            pasos = np.concatenate([np.diff(x[ancla: ancla + juntas + 1]), paso + (propios[juntas:] - paso) * sube])
        sale = x[ancla] + np.concatenate([[0.0], np.cumsum(pasos)])
        falta = union - float(np.interp(sigue, y, sale))
        if mejor is None or abs(falta) < abs(mejor[0]) - 1:
            mejor = falta, sale
    falta, sale = mejor
    sale = sale + falta * np.clip((sale - x[ancla]) / (union - x[ancla]), 0, 1)
    antes, dentro = np.arange(-ancla, 0), sale < union
    return Mapa(np.concatenate([x[:ancla], sale[dentro], [union]]), np.concatenate([_muestra(b, kb + antes), y[dentro], [sigue]])), abs(falta)


def mapas(a, paso, motor: dict) -> tuple[Mapa, Mapa]:
    """Por dónde van A y B en cada muestra de `paso.audio`. Se calculan una vez por cambio."""
    if not hasattr(paso, "mapas"):
        try:
            paso.mapas = _mapas(a.huella, paso.b.huella, paso, motor)
        except Exception as x:       # es solo un dibujo: con lo que se sabe seguro alcanza
            print(f"  No se pudo seguir el cambio beat por beat ({type(x).__name__}: {x})")
            paso.mapas = Mapa([0], [paso.origen]), Mapa([getattr(paso, "union", 0)], [getattr(paso, "sigue", 0)])
    return paso.mapas


def _mapas(a: dict, b: dict, paso, motor: dict) -> tuple[Mapa, Mapa]:
    c, union, sigue = paso.candidata, int(paso.union), int(paso.sigue)
    fija, suelta = Mapa([0], [paso.origen]), Mapa([union], [sigue])
    if c.tecnica.nombre == "relevo de bases":     # cada una a su tempo
        return fija, suelta
    ka, kb, largo = int(a["frag"][c.i]), int(b["frag"][c.j]), int(c.largo)
    q, x, tempo = _rejilla(a, b, ka, kb, largo, paso, motor)
    antes = ka - int(q[0])
    # Unas técnicas ponen el beat elegido de B al empezar el puente y otras al terminar: vale la que cuadra con el final
    b_ = min((_mapa_b(b, x, antes + o, kb, union, sigue, motor["rampa_beats"], tempo) for o in ({0, largo} if tempo == "fijo" else {largo})), key=lambda r: r[1])[0]
    return fija if tempo == "fijo" else Mapa(x, _muestra(a, q)), b_


def plato(datos: dict, papel: str, posicion: float, velocidad: float, duracion: float) -> dict:
    """Si el puente empieza antes que la propia canción (la fusión puede abrir con vueltas de su base), espera quieta en su borde."""
    dentro = 0 <= posicion <= duracion
    return datos | {"papel": papel, "posicion": round(min(max(0.0, posicion), duracion), 3), "velocidad": round(velocidad, 4) if dentro else 0.0, "duracion": round(duracion, 2)}


def platos(a: dict, b: dict, ma: Mapa, mb: Mapa, en: float, inicio: int, fin: int, da: float, db: float) -> list[dict]:
    """Las dos canciones de un cambio en la muestra `en` de su audio. `a` y `b`: sus datos; `da` y `db`: lo que duran."""
    va = lambda d, m, papel, dura: plato(d, papel, m.en(en) / FS, m.velocidad(en), dura)
    if en < inicio:
        return [va(a, ma, "suena", da), plato(b, "sigue", mb.en(inicio) / FS, 0.0, db)]
    if en < fin:
        return [va(a, ma, "sale", da), va(b, mb, "entra", db)]
    return [va(b, mb, "suena", db)]


# --- La onda de cada canción ---


def _marca(archivos: list[Path]) -> str:
    return "|".join([str(_VERSION), *(f"{s.st_size}-{s.st_mtime_ns}" for s in (f.stat() for f in archivos))])


def _picos(archivo: Path, seguir) -> np.ndarray:
    """El pico de cada tramo, leyendo por trozos: la canción entera nunca está en memoria."""
    r = []
    with sf.SoundFile(archivo) as f:
        if f.samplerate != FS:
            raise ValueError(f"{archivo.name} no está a {FS} Hz")
        for x in f.blocks(_PASO * 500, dtype="float32", always_2d=True):
            y = np.abs(x).max(1)
            r.append(np.maximum.reduceat(y, np.arange(0, len(y), _PASO)))
            if not seguir():
                raise InterruptedError
            time.sleep(0.001)      # la música va primero
    return np.concatenate(r) if r else np.zeros(0, np.float32)


def calcular(carpeta: Path, seguir=lambda: True) -> np.ndarray:
    """(4, puntos) de 0 a 255, en el orden de `CAPAS` y con la misma escala. Se guarda junto a la canción."""
    archivos, guardada = [carpeta / "capas" / f"{c}.flac" for c in CAPAS], carpeta / "onda.npz"
    marca = _marca(archivos)
    try:
        with np.load(guardada) as z:
            if str(z["marca"]) == marca:
                return z["onda"]
    except (OSError, ValueError, KeyError, EOFError):     # no está, quedó a medias o es de otra versión
        pass
    except Exception as x:                                # un zip dañado
        print(f"  Se rehace {guardada}: {type(x).__name__}")
    picos = [_picos(f, seguir) for f in archivos]
    n = min(map(len, picos))
    y = np.stack([p[:n] for p in picos])
    y = np.round(y * (255 / max(1e-9, float(y.max(initial=0))))).astype(np.uint8)
    temporal = carpeta / f"onda.{os.getpid()}.tmp"
    try:
        with open(temporal, "wb") as f:
            np.savez_compressed(f, onda=y, marca=marca)
        temporal.replace(guardada)
    except OSError as x:                                  # sin espacio o sin permiso: se vuelve a calcular otro día
        print(f"  No se guardó {guardada}: {x}")
        temporal.unlink(missing_ok=True)
    return y


class Ondas:
    """Atiende los pedidos de ondas de a uno, en un hilo que cede el paso a todo lo demás."""

    def __init__(self, emitir, donde, unos, libre=lambda: True):
        """`donde(id)`: carpeta de la canción o None. `unos(id)`: segundos de sus primeros tiempos. `libre()`: si se puede adelantar trabajo."""
        self.libre, self.antes = libre, deque()
        self.emitir, self.donde, self.unos = emitir, donde, unos
        self.cola: queue.Queue = queue.Queue()
        self.pedidas: set[str] = set()
        self.candado, self.hilo, self.fin = threading.Lock(), None, False

    def pedir(self, id: str) -> None:
        with self.candado:
            if id in self.pedidas or self.fin:      # ya está en camino
                return
            self.pedidas.add(id)
            self.cola.put(id)
            self._abrir()

    def adelantar(self, ids) -> None:
        """Deja guardadas las ondas de estas canciones mientras no suena nada: así ya están cuando toque dibujarlas."""
        with self.candado:
            self.antes = deque(ids)
            if self.antes and not self.fin:
                self._abrir()

    def _abrir(self) -> None:
        if not self.hilo:
            self.hilo = threading.Thread(target=self._atender, name="ondas", daemon=True)
            self.hilo.start()

    def cerrar(self) -> None:
        self.fin = True
        self.cola.put(None)

    def _atender(self) -> None:
        if sys.platform.startswith("linux"):       # ahí cada hilo tiene su propia prioridad
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
        while (id := self._siguiente()) is not None and not self.fin:
            try:
                r = self._una(id)
            except InterruptedError:
                return
            except Exception as x:
                print(f"Sin onda para {id}: {type(x).__name__}: {x}")
                r = {"n": 0}
            with self.candado:
                self.pedidas.discard(id)
            self.emitir("onda", id=id, **r)

    def _siguiente(self) -> str | None:
        """El próximo pedido. Mientras no llega ninguno, adelanta las demás."""
        while True:
            try:
                return self.cola.get(timeout=1)
            except queue.Empty:
                pass
            while self.antes and self.libre() and self.cola.empty() and not self.fin:
                id = self.antes[0]
                try:
                    if carpeta := self.donde(id):
                        calcular(carpeta, lambda: not self.fin and self.libre() and self.cola.empty())
                except InterruptedError:      # llegó un pedido o empezó la música: esta queda para después
                    break
                except Exception as x:
                    print(f"Sin onda para {id}: {type(x).__name__}: {x}")
                with self.candado:
                    if self.antes and self.antes[0] == id:
                        self.antes.popleft()

    def _una(self, id: str) -> dict:
        carpeta = self.donde(id)
        if carpeta is None:
            return {"n": 0}
        y = calcular(carpeta, lambda: not self.fin)
        return {"paso_s": PASO_S, "n": int(y.shape[1]), "capas": {c: base64.b64encode(x.tobytes()).decode() for c, x in zip(CAPAS, y)},
                "unos": [round(float(t), 3) for t in self.unos(id)]}
