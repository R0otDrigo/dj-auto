"""Modo con base: las voces y melodías de varias canciones, en su momento hit, sobre un solo ritmo que no para.

La base es la batería de un tramo muy regular de la biblioteca, en vuelta y sin costuras. Cada canción se coloca beat a beat
sobre esa rejilla y canta siempre sobre sus propios acordes y su propio bajo: por eso las notas no chocan. Las voces entran y
salen con frases completas. Todo se mide en el audio final y lo que rompe una regla se descarta diciendo por qué.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from dataclasses import dataclass, field
from math import ceil, floor
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto.analisis.capas import existen
from dj_auto.analisis.volumen import lufs, nivel, ponderar
from dj_auto.audio import ErrorAudio, buscar_ffmpeg
from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.huella import voz as v
from dj_auto.huella.calcular import NOTAS, PLANTILLAS
from dj_auto.huella.ganchos import bloques
from dj_auto.motor import medir
from dj_auto.motor.dj import Biblioteca_DJ, _plano
from dj_auto.motor.estirar import FS, deformar
from dj_auto.motor.matriz import _normal, _parecido_tonal
from dj_auto.motor.sesion import _simple, buscar
from dj_auto.tecnicas import piezas as pz
from dj_auto.tecnicas.base import BAJO, BATERIA, MELODIA, VOZ, Mezcla, curva, muestras_beats

MARGEN = 16                      # beats que se preparan antes y después de cada tramo, para unir y para medir
ANTES = int(0.015 * FS)          # las vueltas de la base se cruzan justo antes del golpe
CRUCE = int(0.010 * FS)


class ErrorEdit(ValueError):
    """No alcanza para un edit. `descartadas` dice por qué salió cada canción."""

    def __init__(self, texto: str, descartadas=()):
        self.descartadas = list(descartadas)
        super().__init__(texto + "".join(f"\n  - {d['nombre']}: {d['motivo']}" for d in self.descartadas))


@dataclass
class Base:
    cancion: object
    beat: int                    # primer beat del tramo en la canción
    compases: int
    nota: float
    datos: dict
    loop: np.ndarray | None = None     # (batería y bajo, un beat antes + compases + un beat, 2)
    semitonos: int = 0
    golpe: int = 0               # semicorchea con el golpe más fuerte, para los redobles


@dataclass
class Tramo:
    """Lo que se usa de una canción. Todo en beats contados desde `beat`."""

    cancion: object
    beat: int
    largo: int
    entra: float                 # donde empieza la primera frase completa; negativo si se adelanta al uno
    sale: float                  # donde termina la última
    canta: float                 # parte del tramo con voz
    nota: float
    energia: float
    estirado: float
    croma: np.ndarray
    calla: float = 99.0          # silencio que sigue a la última frase, antes de otra que ya no entra
    semitonos: int = 0
    capas: np.ndarray | None = None    # ya sobre la rejilla; el beat 0 cae en `cero`
    cero: int = 0
    ganancia: float = 1.0
    inicio: int = 0              # beat del edit donde empieza el coro
    musica: int = 0              # beat del edit donde su música toma el relevo
    separacion: float = 0.0
    detalle: dict = field(default_factory=dict)


# --- Elegir ---

def cambio_tempo(t: np.ndarray, bpm: float) -> float:
    """Mayor cambio de velocidad en 8 beats seguidos al llevar esos beats a `bpm`."""
    n = min(8, len(t) - 1)
    return float(np.abs((t[n:] - t[:-n]) / (n * 60 / bpm) - 1).max())


def cambios(bpm, canciones) -> np.ndarray:
    """Cuánto cambia cada canción para ir a cada tempo, contada normal, a la mitad o al doble."""
    r = np.atleast_1d(bpm)[:, None, None] / (np.asarray(canciones, float)[None, :, None] * np.array([1, 0.5, 2])) - 1
    return np.take_along_axis(r, np.abs(r).argmin(2)[..., None], 2)[..., 0]


def elegir_tempo(base: float, canciones: list[float], limite: float) -> tuple[float, int, float]:
    """El tempo que deja entrar a más canciones y, entre esos, el que menos estira el conjunto con su base."""
    t = base * np.linspace(1 - limite, 1 + limite, 161)
    r = np.abs(cambios(t, canciones))
    entran = r <= limite
    costo = (np.where(entran, r, 0) ** 2).sum(1) + (t / base - 1) ** 2
    k = int(np.lexsort((costo, -entran.sum(1)))[0])
    return float(t[k]), int(entran[k].sum()), float(costo[k])


def dibujos(h: dict) -> np.ndarray:
    """Golpes de batería (grave, medio y agudo) del primer compás de cada fragmento."""
    return _normal(h["f_patron"][:, :3, :16].reshape(len(h["frag"]), -1))


def tramos_base(c, bpm: float, tipico: np.ndarray, plantilla: str, cfg: dict) -> list[Base]:
    """Tramos que pueden dar vueltas: regulares, con el ritmo del género, batería llena y casi sin voz filtrada."""
    h, cb, salida = c.huella, cfg["con_base"], []
    lugar, t, p = {int(k): f for f, k in enumerate(h["frag"])}, h["tiempos"], dibujos(h)
    bateria, propia = h["db"][:, BATERIA], h.get(f"f_{plantilla}")
    lleno = np.percentile(bateria, 90)
    campana = lambda x, ancho: float(np.exp(-((x / ancho) ** 2)))
    for n in cb["loop_compases"]:
        for k in map(int, h["frag"]):
            if k < 1 or k + 4 * n + 1 >= len(t) or any(k + 4 * m not in lugar for m in range(n)):
                continue
            estira = cambio_tempo(t[k: k + 4 * n + 1], bpm)
            if estira > cfg["reglas"]["tempo_max"]:
                continue
            f, paso = [lugar[k + 4 * m] for m in range(n)], np.diff(t[k: k + 4 * n + 1])
            fuerza = bateria[k: k + 4 * n].reshape(n, 4).mean(1)
            genero = float(np.clip(p[f] @ tipico, 0, 1).mean())
            d = {"genero": genero if propia is None else 0.5 * genero + 0.5 * float(propia[f].mean()),
                 "repite": float(np.clip((p[f] * np.roll(p[f], -1, 0)).sum(1), 0, 1).mean()),
                 "llena": campana(max(0.0, lleno - fuerza.mean()), 5), "pareja": campana(np.ptp(fuerza), 4),
                 "regular": campana(paso.std() / paso.mean(), 0.015), "sin_voz": 1 - float(h["voz_beat"][k: k + 4 * n].mean()),
                 "tempo": campana(estira, 0.05)}
            nota = sum(cb["pesos_base"][x] * y for x, y in d.items()) / sum(cb["pesos_base"].values())
            medio = h["f_patron"][f, 1, :16].mean(0)
            salida.append(Base(c, k, n, nota + 0.02 * (n > 4), d | {"estirado": estira}, golpe=1 + int(medio[1:].argmax())))
    return sorted(salida, key=lambda b: -b.nota)


def tramos_cancion(c, bpm: float, maximo: int, cfg: dict) -> tuple[list[Tramo], str]:
    """Coros que caben enteros, con frases completas, del mejor al peor. Si no hay, el motivo."""
    h, cb, salida, motivos = c.huella, cfg["con_base"], [], set()
    t, u, beats = h["tiempos"], h["unos"], np.arange(len(h["tiempos"]))
    fr = np.interp(h["frases"], t, beats) if len(h["frases"]) else np.zeros((0, 2))
    con_voz = float(h["voz_beat"].mean()) > 0.2
    en_hit, bordes = np.zeros(len(h["compases"]) + 1), {int(x) for y in h["hits"] for x in y[:2]}
    for a, b in bloques(h):
        en_hit[a:b] = 1
    minimo = min(cb["compases_minimo"], maximo)
    for a, b, nota in h["hits"]:
        a, b, k = int(a), int(b), int(h["compases"][int(a)])
        for n in sorted({*range(minimo, maximo + 1, 4), min(b - a, maximo)}):
            fin = k + 4 * n
            if n < minimo or fin >= len(t) - 1 or not u[k: fin + 1: 4].all():
                motivos.add("la cuenta del compás se rompe en su coro")
                continue
            estira = cambio_tempo(t[max(0, k - 8): fin + 5], bpm)
            if estira > cfg["reglas"]["tempo_max"]:
                motivos.add(f"en su coro habría que cambiarle el tempo {estira * 100:.0f} %")
                continue
            # Solo frases enteras: desde la que arranca con el coro hasta la última que alcanza a terminar
            si = fr[(fr[:, 1] > k + 0.15) & (fr[:, 0] >= k - cb["anacrusa_beats"]) & (fr[:, 1] <= fin + cb["cola_beats"])] - k
            canta = float((np.minimum(si[:, 1], 4 * n) - np.maximum(si[:, 0], 0)).clip(0).sum() / (4 * n))
            if con_voz and (canta < cb["canta_minimo"] or si[0, 0] > 4 or si[-1, 1] < 4 * n - 6):
                motivos.add("ningún coro empieza y termina con frases completas")
                continue
            entra, sale = (float(si[0, 0]), float(si[-1, 1])) if len(si) else (0.0, 0.0)
            puntos = (0.35 * nota + 0.25 * canta + 0.2 * en_hit[a: a + n].mean() + 0.1 * (a + n in bordes) + 0.1 * n / maximo
                      - 0.03 * (max(0, -entra - 2) + max(0, entra) + max(0, sale - 4 * n - 1) + max(0, 4 * n - sale - 2)))
            f = (h["frag"] >= k) & (h["frag"] < fin)
            salida.append(Tramo(c, k, 4 * n, entra, sale, canta, float(puntos), float(np.median(h["f_densidad"][f]) + 0.02 * h["lufs"]),
                                estira, (h["croma"][k:fin] + 0.5 * h["croma_voz"][k:fin]).mean(0), float(min(fr[fr[:, 0] > k + sale, 0], default=k + sale + 99) - k - sale)))
    salida.sort(key=lambda x: -x.nota)
    return salida, "; ".join(sorted(motivos)) or "no se le encontró un coro"


def parecido(a, tono_a, b, tono_b, giro: int) -> float:
    """Qué tan bien se llevan las notas de dos tramos si el segundo sube `giro` semitonos más que el primero."""
    croma = float(np.clip(_normal(a) @ _normal(np.roll(b, giro)), 0, 1))
    return 0.6 * croma + 0.4 * _parecido_tonal(tono_a, ((tono_b[0] + giro) % 12, tono_b[1]))


def afinar(tramos: list[Tramo], maximo: int, castigo: float) -> None:
    """Transpone lo menos posible para que cada canción se lleve bien con la siguiente."""
    giros = np.arange(-maximo, maximo + 1)
    nota, atras = -castigo * np.abs(giros), []
    for a, b in zip(tramos, tramos[1:]):
        par = {g: parecido(a.croma, a.cancion.huella["tono"], b.croma, b.cancion.huella["tono"], g) for g in range(-2 * maximo, 2 * maximo + 1)}
        m = nota[:, None] + np.array([[par[int(y - x)] for y in giros] for x in giros])
        atras.append(m.argmax(0))
        nota = m.max(0) - castigo * np.abs(giros)
    k = int(nota.argmax())
    for x, previo in zip(tramos[::-1], [*atras[::-1], None]):
        x.semitonos = int(giros[k])
        k = int(previo[k]) if previo is not None else k


# --- Preparar el audio ---

def ataque(x: np.ndarray, cerca: int, margen: int) -> int:
    """Muestra donde de verdad arranca el golpe más fuerte alrededor de otra."""
    p = max(0, cerca - margen)
    e = np.convolve(np.abs(x[p: cerca + margen]).max(1), np.ones(64) / 64, "same")
    k = int(e.argmax())
    return p + int(np.flatnonzero(e[: k + 1] >= 0.15 * e[k])[0])


def seguir_golpes(c, vecinos: int = 2) -> np.ndarray:
    """Tiempos de los beats llevados al golpe real de la batería, en segundos. Sirve en música tocada en vivo, que se mueve de un beat a otro."""
    ms, t = FS // 1000, c.huella["tiempos"]
    x = c.capas[BATERIA].mean(1)
    x = (x[: len(x) // ms * ms].reshape(-1, ms) ** 2).mean(1)
    suma, piso, n = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)]), 0.02 * x.mean() + 1e-12, 12
    i, sube = np.arange(n, len(x) - n), np.zeros(len(x))
    sube[i] = np.log((suma[i + n] - suma[i]) / n + piso) - np.log((suma[i] - suma[i - n]) / n + piso)
    k = np.round(t * FS / ms).astype(int)
    dentro = (k > 50) & (k < len(x) - 50)
    trozos = sube[np.clip(k, 50, len(x) - 51)[:, None] + np.arange(-40, 41)]
    d = np.where(dentro & (trozos.max(1) > np.percentile(trozos.max(1), 35)), trozos.argmax(1) - 40.0, np.nan) * ms / FS
    cerca = [d[max(0, j - vecinos): j + vecinos + 1] for j in range(len(d))]
    return t + np.array([np.nanmedian(y) if np.isfinite(y).any() else 0.0 for y in cerca])


def colocar(c, desde: int, hasta: int, beat: int, semitonos: int, cfg: dict, capas=slice(None), tiempos=None) -> np.ndarray:
    """Capas de una canción entre dos beats, con cada beat en su lugar de la rejilla. Fuera de la canción hay silencio."""
    t = muestras_beats(c.huella) if tiempos is None else tiempos * FS
    a, b = max(0, desde), min(len(t) - 1, hasta)
    orig, corte = t[a: b + 1], max(0, int(t[a]) - FS)
    x = c.capas[capas, corte: int(orig[-1]) + 2 * FS]
    y = deformar(x.transpose(0, 2, 1).reshape(2 * len(x), -1), orig - corte, (np.arange(a, b + 1) - desde) * beat, cfg["motor"]["error_segmento_ms"], semitonos)
    salida, p = np.zeros((2 * len(x), (hasta - desde) * beat), np.float32), (a - desde) * beat
    salida[:, p: p + y.shape[1]] = y[:, : salida.shape[1] - p]
    return salida.reshape(len(x), 2, -1).transpose(0, 2, 1)


def tender(loop: np.ndarray, beat: int, orden: list[int]) -> np.ndarray:
    """Compases del loop uno tras otro en ese orden. Cada unión cruza dos sonidos que venían hacia el mismo golpe."""
    compas, sube = 4 * beat, (np.arange(CRUCE, dtype=np.float32) / CRUCE)[:, None]
    y = np.zeros((len(loop), len(orden) * compas + ANTES + CRUCE, 2), np.float32)
    for i, c in enumerate(orden):
        trozo = loop[:, beat + c * compas - ANTES: beat + (c + 1) * compas - ANTES + CRUCE].copy()
        trozo[:, :CRUCE] *= sube
        trozo[:, -CRUCE:] *= 1 - sube
        y[:, i * compas: i * compas + trozo.shape[1]] += trozo
    return y[:, ANTES: ANTES + len(orden) * compas]


def probar(q: Tramo, base: Base, beat: int, detector, cfg: dict) -> str:
    """Monta el tramo sobre la base y mide si van juntos. Devuelve el motivo si no sirve."""
    tope, propios, numero = cfg["reglas"]["separacion_ms"], q.cancion.huella["tiempos"], np.arange(len(q.cancion.huella["tiempos"]))
    vuelta = tender(base.loop[:1], beat, [k % base.compases for k in range((q.largo + 2 * MARGEN) // 4)])[0]
    q.cero, mejor = MARGEN * beat, (float("inf"), None, {}, 0.0, propios)
    for nombre in ("del análisis", "ajustada golpe a golpe"):
        t = propios if nombre == "del análisis" else seguir_golpes(q.cancion)
        estira = cambio_tempo(t[max(0, q.beat - 8): q.beat + q.largo + 5], 60 * FS / beat)
        if estira > cfg["reglas"]["tempo_max"]:
            continue
        q.capas = colocar(q.cancion, q.beat - MARGEN, q.beat + q.largo + MARGEN, beat, q.semitonos, cfg, tiempos=t)
        medir_ritmo(vuelta, q, q.cero, q.cero + q.largo * beat, beat, detector, cfg)
        if q.separacion < mejor[0]:
            mejor = q.separacion, q.capas, q.detalle | {"rejilla": nombre}, estira, t
        if mejor[0] <= cfg["con_base"]["separacion_comoda_ms"]:   # con margen de sobra no hace falta moverla más
            break
    q.separacion, q.capas, q.detalle, q.estirado, t = mejor
    if q.separacion <= tope:
        # Las frases están en segundos de la canción: con otra rejilla caen en otro lugar del beat
        q.entra, q.sale = (float(np.interp(np.interp(q.beat + x, numero, propios), t, numero) - q.beat) for x in (q.entra, q.sale))
        return ""
    q.capas = None
    return f"sus golpes quedan a {q.separacion} ms de la base y el máximo es {tope} ms" if np.isfinite(q.separacion) else "no se pudo medir su ritmo contra la base"


def medir_ritmo(base: np.ndarray, p: Tramo, desde: int, hasta: int, beat: int, detector, cfg: dict) -> None:
    """Separación entre los golpes de la base y los de la batería propia de la canción, estirada igual aunque no suene."""
    nada = np.zeros((4, 1, 2), np.float32)
    m = Mezcla(a=nada, b=nada, a_cruda=base, b_cruda=p.capas[:VOZ].sum(0), inicio=desde, entrada=desde, fin=hasta, beat=beat,
               juntas=(desde, hasta), a_golpes=base, b_golpes=p.capas[BATERIA])
    p.detalle = {k: x for k, x in p.detalle.items() if k == "rejilla"}
    p.separacion = round(medir.separacion(m, detector, p.detalle, cfg["reglas"]["confirmar_ms"]), 1)


# --- Armar ---

def planear(ps: list[Tramo], cb: dict) -> int:
    """Pone cada canción en su beat. Entre dos hay los compases que haga falta para que nadie pise a nadie. Devuelve el final."""
    fin = 0
    for n, p in enumerate(ps):
        if n:
            cola = max(0.0, ps[n - 1].sale - ps[n - 1].largo)
            union = 4 * max(cb["union_compases"], ceil((cola + max(0.0, -p.entra) + 0.5) / 4))
            p.inicio = fin + union
            # La música cambia cuando el que sale termina de cantar: cada voz va sobre sus propios acordes
            p.musica = fin + max(0, min(ceil(cola), floor(union + min(0.0, p.entra))))
        else:
            p.inicio = p.musica = 4 * cb["intro_compases"]
        fin = p.inicio + p.largo
    return fin + 4 * ceil(max(0.0, ps[-1].sale - ps[-1].largo - 0.2) / 4)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt((x ** 2).mean() + 1e-12)) if len(x) else 1e-6


def armar(base: Base, ps: list[Tramo], beat: int, azar, detector, cfg: dict) -> dict:
    """El edit completo con sus medidas. `ps` en el orden en que suenan."""
    cb, final = cfg["con_base"], planear(ps, cfg["con_base"])
    s = lambda b: int(round(b * beat))
    total, ini, corto = s(final + 8), s(ps[0].inicio), int(0.01 * FS)
    inicios, orden, k = {final // 4} | {p.inicio // 4 for p in ps}, [], -1
    for c in range(final // 4 + 2):    # cada canción empieza en el primer compás de la vuelta
        k = 0 if c in inicios else k + 1
        orden.append(k % base.compases)
    bateria, bajo_base = tender(base.loop, beat, orden)
    # Muestras donde se corta o se une algo: ahí se buscan clics
    uniones = {s(4 * c) - ANTES + CRUCE // 2 for c in range(1, len(orden)) if orden[c] != orden[c - 1] + 1} | {s(b) for p in ps for b in (p.musica, p.inicio)} | {s(final)}
    # Intro: primero la batería, luego se suma el bajo de la base si va con la primera canción
    bajo_base *= curva(total, [(s(8) - corto, 0), (s(8), 1), (ini - corto, 1), (ini, 0)]) if base.datos["bajo"] else 0
    resto, notas, voces, bajos = bajo_base.copy(), [], [], [medir._db(bajo_base) > base.datos["bajo_ref"] - 12]
    fuerte = int(np.argmax([p.energia + 0.3 * p.nota for p in ps]))
    entradas, cortadas, ultimo = [], [], ""

    # Cómo se prepara cada entrada
    for n, p in enumerate(ps):
        libre = p.inicio + min(0.0, p.entra) - (ps[n - 1].inicio + ps[n - 1].sale if n else 0)
        opciones = ["redoble", "respiro"] + ["gancho repetido"] * (libre >= 2.5 and -0.2 <= p.entra <= 0.5)
        elige = "respiro" if n == fuerte else str(azar.choice([o for o in opciones if o != ultimo]))
        ultimo = elige
        entradas.append(elige)

    for n, p in enumerate(ps):
        o, x = s(p.inicio) - p.cero, p.capas[BAJO:] * p.ganancia     # `o`: muestra del edit donde empieza esta pieza
        largo, en = x.shape[1], lambda b, o=o: s(b) - o
        sigue = ps[n + 1] if n + 1 < len(ps) else None
        hasta = sigue.musica if sigue else final
        van = lambda a, b: parecido(a.croma, a.cancion.huella["tono"], b.croma, b.cancion.huella["tono"], b.semitonos - a.semitonos) >= cb["armonia_minima"]
        # Las melodías solo se cruzan si sus notas se llevan; el bajo siempre pasa de una vez
        entra_m = beat if n and van(ps[n - 1], p) else corto
        sale_m = 4 * beat if sigue is None else beat if van(p, sigue) else corto
        x[0] *= curva(largo, [(en(p.musica) - corto, 0), (en(p.musica), 1), (en(hasta) - corto, 1), (en(hasta), 0)])
        x[1] *= curva(largo, [(en(p.musica) - entra_m, 0), (en(p.musica), 1), (en(hasta), 1), (en(hasta) + sale_m, 0)]) ** (1 if sigue else 2)
        # Voz: de la primera a la última frase completa, con lugar para que el final respire
        a, b = en(p.inicio + p.entra), en(p.inicio + p.sale)
        proxima = sigue.inicio + min(0.0, sigue.entra) if sigue else final + 4
        if sigue and entradas[n + 1] == "gancho repetido":
            proxima = sigue.inicio - 2
        hueco = proxima - (p.inicio + p.sale)
        h, db = p.cancion.huella, 20 * np.log10(p.ganancia)
        if p.canta:   # en la voz sin tocar tiene que haber silencio donde se abre y donde se cierra
            suena = v.limpiar(medir._db(x[2]) > h["voz_umbral"] + db, cfg["huella"])
            cortadas += [p.cancion.nombre] * any(suena[int(k / FS / v.CUADRO_S)] for k in (a - int(0.05 * FS), b + int(0.08 * FS)))
        x[2] *= curva(largo, [(a - int(0.06 * FS), 0), (a - int(0.03 * FS), 1), (b + int(0.04 * FS), 1), (b + int(np.clip(min(hueco, p.calla) * beat / FS - 0.05, 0.09, 0.3) * FS), 0)])
        if p.canta and hueco >= 1.6:
            pz.eco(x[2], b, beat, min(3, int(hueco - 0.6)))
            notas.append(f"eco en la última palabra de {p.cancion.nombre}")
        if entradas[n] == "gancho repetido":
            fuente = x[1:, en(p.inicio): en(p.inicio + 1)].sum(0)
            if _rms(fuente) > 0.02:
                trozo = pz.repeticion(fuente, beat, (0.5, 0.5, 0.25, 0.25, 0.25, 0.25))
                x[1, en(p.inicio) - len(trozo): en(p.inicio)] *= 0.4
                x[2, en(p.inicio) - len(trozo): en(p.inicio)] += trozo
                uniones |= {s(p.inicio - 2)}
            else:
                entradas[n] = "redoble"
        # A mitad del coro la voz se queda un compás sola con la batería
        for c in range(8, p.largo // 4 - 3, 8):
            presente = p.cancion.huella["voz_beat"][p.beat + 4 * c - 4: p.beat + 4 * c].mean()
            if c == 8 and presente > 0.6 and azar.random() < cb["voz_sola"]:
                q, r = en(p.inicio + 4 * c - 4), en(p.inicio + 4 * c)
                x[:2] *= curva(largo, [(q - corto, 1), (q, 0), (r - corto, 0), (r, 1)])
                notas.append(f"{p.cancion.nombre}: un compás de voz sola con la batería")
                uniones |= {s(p.inicio + 4 * c - 4), s(p.inicio + 4 * c)}
        i, j = max(0, o), min(total, o + largo)
        resto[i:j] += x[:, i - o: j - o].sum(0)
        activa, q = np.zeros(total // int(v.CUADRO_S * FS) + 2, bool), int(round(i / FS / v.CUADRO_S))
        canta = v.limpiar(medir._db(x[2, i - o: j - o]) > h["voz_umbral"] + db, cfg["huella"]) if h["voz_umbral"] < 0 else np.zeros(1, bool)
        for lista, y in ((voces, canta), (bajos, medir._db(x[0, i - o: j - o]) > np.percentile(h["db"][:, BAJO], 75) + db - 12)):
            una = activa.copy()
            una[q: q + len(y)] = y[: len(una) - q]
            lista.append(una)

    # Remates de la base, ahora que se sabe qué suena encima
    intacto = (bateria + bajo_base)[:ini].copy()
    golpe = base.loop[0, ataque(base.loop[0], beat + base.golpe * beat // 4, beat // 8):][: beat // 2]

    def rematar(que: str, b: int, beats: float) -> str:
        """Devuelve el que de verdad se hizo."""
        q, r = s(b - beats), s(b)
        # Un respiro sin nada que suene encima no es un respiro: es un hueco
        if que == "respiro" and _rms(resto[q:r]) < 0.25 * _rms(bateria[s(b - 4): q] + resto[s(b - 4): q]):
            que = "redoble"
        if que == "redoble":
            veces = (0.5, 0.5, 0.25, 0.25, 0.25, 0.25) if beats == 2 else (0.25,) * 4
            trozo = pz.repeticion(golpe, beat, veces)
            uniones.update((q, r - ANTES))
            bateria[q - corto // 4: r - ANTES] *= curva(r - ANTES - q + corto // 4, [(0, 1), (corto // 4, 0)])
            bateria[q: q + len(trozo) - ANTES] += trozo[: len(trozo) - ANTES] * curva(len(trozo) - ANTES, [(len(trozo) - ANTES - 200, 1), (len(trozo) - ANTES, 0)])
        else:
            uniones.update((q, r - ANTES))
            bateria[q - corto: r - ANTES + 200] *= curva(r - ANTES + 200 - q + corto, [(0, 1), (corto, 0), (r - ANTES - q + corto, 0), (r - ANTES - q + corto + 200, 1)])
        return que

    for n, p in enumerate(ps):
        if n == fuerte:
            q = s(p.inicio) - 4 * beat
            resto[q: q + 4 * beat] += pz.subida(4 * beat, cb["subida"] * _rms(resto[q: q + 4 * beat] + bateria[q: q + 4 * beat]), azar)
        if entradas[n] != "gancho repetido":
            entradas[n] = rematar(entradas[n], p.inicio, 2 if entradas[n] == "redoble" else 1)
        notas.append(f"{p.cancion.nombre} entra con {entradas[n]}{' y subida' if n == fuerte else ''}")
        for c in range(8, p.largo // 4 - 3, 8):
            rematar(str(azar.choice(["redoble", "respiro"])), p.inicio + 4 * c, 1)
    bateria *= curva(total, [(s(final + 0.25), 1), (s(final + 0.9), 0)])    # termina con un golpe, no a mitad de camino
    x = bateria + resto

    # Volumen parejo por compás, como un DJ con el fader; el intro queda algo más bajo para que la entrada se sienta
    y, primero, db = ponderar(x, FS) ** 2, ps[0].inicio // 4, np.zeros(final // 4)
    centros = lambda: 10 ** (curva(total, [(s(4 * c + 2), g) for c, g in enumerate(db)]) / 20)
    for _ in range(3):   # el fader se mueve de a poco entre compases, así que se corrige lo que quedó
        z = y * centros() ** 2
        por_compas = np.array([nivel(z[s(4 * c): s(4 * c + 4)]) for c in range(len(db))])
        falta = np.median(por_compas[primero:]) - por_compas - cb["intro_db"] * (np.arange(len(db)) < primero)
        db = np.clip(db + np.sign(falta) * np.maximum(0, np.abs(falta) - 0.7), -6, 6)
    x *= centros()
    x = x[: int(np.flatnonzero(np.abs(x).max(1) > 1e-3)[-1]) + FS // 4].copy()    # sin silencio de sobra al final
    x[-FS // 4:] *= np.linspace(1, 0, FS // 4, dtype=np.float32)[:, None]
    x *= min(10 ** ((cfg["motor"]["volumen_lufs"] - lufs(x[:s(final)], FS)) / 20), cfg["motor"]["pico_maximo"] / float(np.abs(x).max()))

    for n, p in enumerate(ps):
        o, hasta = s(p.inicio) - p.cero, ps[n + 1].musica if n + 1 < len(ps) else final
        i, j = max(0, o), min(s(final), o + p.capas.shape[1])
        local = np.zeros((p.capas.shape[1], 2), np.float32)
        local[i - o: j - o] = bateria[i:j]
        medir_ritmo(local, p, s(p.musica) - o, s(hasta) - o, beat, detector, cfg)
    return {"audio": x, "final": final, "notas": notas, "beat": beat,
            "medidas": medidas(x, ps, voces, bajos, sorted(uniones), cortadas, intacto, final, beat, cfg)}


def medidas(x: np.ndarray, ps: list[Tramo], voces: list, bajos: list, uniones: list[int], cortadas: list[str], intacto: np.ndarray, final: int, beat: int, cfg: dict) -> dict:
    """Lo que se comprueba en el audio terminado. `intacto`: el intro sin remates, para conocer los silencios propios del ritmo."""
    y, r = ponderar(x, FS) ** 2, cfg["reglas"]
    pares = lambda xs: max((medir._racha(a[: min(len(a), len(b))] & b[: min(len(a), len(b))]) for k, a in enumerate(xs) for b in xs[k + 1:]), default=0.0) * FS / beat
    salto = lambda b: nivel(y[b * beat: (b + 4) * beat]) - nivel(y[(b - 4) * beat: b * beat])
    saltos = [round(salto(b), 1) for b in sorted({q for p in ps[1:] for q in (p.musica, p.inicio)})]
    cuerpo = np.array([nivel(y[b * beat: (b + 4) * beat]) for b in range(ps[0].inicio, final, 4)])
    hueco = lambda z, a, b: round(medir.hueco(z, Mezcla(a=x, b=x, a_cruda=x, b_cruda=x, inicio=(a + 4) * beat, entrada=0, fin=(b - 4) * beat, beat=beat), r["hueco_db"]), 2)
    entra = ps[0].inicio
    m = {"voces_juntas_beats": round(pares(voces), 2), "bajos_juntos_beats": round(pares(bajos), 2),
         "separacion_ms": max((p.separacion for p in ps), default=0.0), "estirado": round(max(p.estirado for p in ps), 3),
         "entrada_db": round(salto(ps[0].inicio), 1), "saltos_db": saltos, "compas_mas_bajo_db": round(float((cuerpo - np.median(cuerpo)).min()), 1), "voz_cortada": cortadas, "hueco_s": hueco(y, entra, final), "hueco_intro_s": hueco(y, 0, entra), "hueco_propio_s": hueco(ponderar(intacto, FS) ** 2, 0, entra),
         "pico": round(float(np.abs(x).max()), 3), "clics_en": medir.clics(x, uniones), "uniones_revisadas": len(uniones),
         "lufs": round(lufs(x, FS), 1), "silencio_final": bool(np.abs(x[-20:]).max() < 1e-3)}
    rotas = [f"dos voces juntas {m['voces_juntas_beats']} beats"] * (m["voces_juntas_beats"] > r["voces_juntas_beats"])
    rotas += [f"dos bajos juntos {m['bajos_juntos_beats']} beats"] * (m["bajos_juntos_beats"] > r["bajos_juntos_beats"])
    rotas += [f"salto de volumen de {z} dB" for z in saltos if abs(z) > r["salto_db"]]
    rotas += [f"la primera entrada salta {m['entrada_db']} dB"] * (abs(m["entrada_db"]) > r["salto_intencional_db"])
    rotas += [f"se corta la voz de {z}" for z in cortadas]
    rotas += [f"un compás cae {m['compas_mas_bajo_db']} dB: se siente vacío"] * (m["compas_mas_bajo_db"] < -cfg["con_base"]["vacio_db"])
    # En el intro la base va sola: el silencio entre sus propios golpes no es un error, pero un remate no puede alargarlo
    rotas += [f"hueco de {m['hueco_s']} s"] * (m["hueco_s"] > r["hueco_s"]) + ["saturación"] * (m["pico"] >= 1)
    rotas += [f"hueco de {m['hueco_intro_s']} s en el intro"] * (m["hueco_intro_s"] > max(r["hueco_s"], m["hueco_propio_s"] + 0.05))
    rotas += [f"clic en {m['clics_en']} s"] * bool(m["clics_en"])
    return m | {"rotas": rotas}


# --- Entrada principal ---

def elegir_base(cfg: dict, bib, ritmo: str, fichas: list[dict]) -> tuple[Base, float]:
    """La base y el tempo común. `ritmo`: dembow, cumbia... o parte del nombre de una canción."""
    cb, limite = cfg["con_base"], cfg["reglas"]["tempo_max"] - cfg["con_base"]["tempo_margen"]
    generos, conocidos = {_plano(g): fs for g, fs in bib.generos().items()}, {_plano(k): _plano(g) for k, g in cb["ritmos"].items()}
    opciones = generos.get(conocidos.get(_plano(ritmo), _plano(ritmo)), [])
    if not opciones and _plano(ritmo) not in conocidos:
        try:
            opciones = [buscar(bib.fichas, ritmo)]
        except ValueError as e:
            raise ErrorEdit(f"No conozco ese ritmo. Usa {', '.join(cb['ritmos'])} o una canción. {e}") from None
    listas = [f for f in opciones if existen(carpeta(cfg, "biblioteca") / f["id"] / "capas")] or opciones
    if not listas:
        raise ErrorEdit(f"No hay canciones de {ritmo} en la biblioteca para sacar la base")
    bpms = [f["bpm"] for f in fichas]
    planes = sorted(((-n, costo, k) for k, f in enumerate(listas) for _, n, costo in [elegir_tempo(f["bpm"], bpms, limite)]))
    entran = -planes[0][0]
    planes = [p for p in planes if -p[0] == entran][: cb["bases_a_comparar"]]
    canciones = [bib.cargar(listas[k]) for *_, k in planes]
    if any(c.confiable for c in canciones):
        canciones, planes = zip(*[(c, p) for c, p in zip(canciones, planes) if c.confiable])
    tipico = _normal(np.median(np.concatenate([dibujos(c.huella) for c in canciones]), 0))
    plantilla = _plano(ritmo) if _plano(ritmo) in PLANTILLAS else ""
    mejores = []
    for c, (_, _, k) in zip(canciones, planes):
        bpm = elegir_tempo(listas[k]["bpm"], bpms, limite)[0]
        r = cambios(bpm, bpms)[0]
        estira = float(np.sqrt((r[np.abs(r) <= limite] ** 2).mean())) if entran else 0.0
        for b in tramos_base(c, bpm, tipico, plantilla, cfg)[:1]:
            b.nota -= cb["peso_estirado"] * estira / limite + cb["base_ajena"] * (c.id in {f["id"] for f in fichas})
            mejores.append((b.nota, len(mejores), b, bpm))
    if not mejores:
        raise ErrorEdit(f"No encontré un tramo de {ritmo} lo bastante regular para darle vueltas")
    _, _, b, bpm = max(mejores)
    return b, bpm


def exportar(x: np.ndarray, ruta: Path, formatos: list[str]) -> tuple[Path, list[str], str]:
    """WAV de 16 bits y, con FFmpeg, los formatos para compartir. Devuelve la ruta pedida, los archivos y un aviso."""
    pedido, wav, aviso = ruta.suffix.lower(), ruta.with_suffix(".wav"), ""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    sf.write(wav, x, FS, subtype="PCM_16")
    hechos = [str(wav)]
    for f in dict.fromkeys([*([pedido[1:]] if pedido in (".mp3", ".m4a") else []), *formatos]):
        codec = {"mp3": ["-c:a", "libmp3lame", "-b:a", "320k"], "m4a": ["-c:a", "aac", "-b:a", "256k"]}[f]
        try:
            r = subprocess.run([buscar_ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(wav), *codec, str(wav.with_suffix("." + f))],
                               capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode:
                raise ErrorAudio(r.stderr.decode("utf-8", "replace").strip()[-200:])
            hechos.append(str(wav.with_suffix("." + f)))
        except (ErrorAudio, OSError) as e:
            aviso = f"No se pudo hacer el {f.upper()}: {e}"
    return ruta if str(ruta) in hechos else wav, hechos, aviso


def _tono(h: dict, giro: int = 0) -> str:
    return f"{NOTAS[(int(h['tono'][0]) + giro) % 12]} {'mayor' if h['tono'][1] else 'menor'}"


def crear_edit(cfg: dict, ritmo: str, textos: list[str], compases: int | None = None, semilla: int = 1, salida: str | Path | None = None,
               perfil_pedido: str | None = None, avisar=print, detector=None) -> tuple[Path, dict]:
    """Hace el edit y lo guarda. Devuelve (archivo, reporte). Si no alcanza, lanza `ErrorEdit` con los motivos.

    `textos`: parte del nombre o identificador de 2 a 6 canciones. `compases`: lo más que suena el coro de cada una.
    """
    t0, cb, reglas = time.perf_counter(), cfg["con_base"], cfg["reglas"]
    maximo = compases or cb["compases"]
    if not 4 <= maximo <= 32:
        raise ErrorEdit("Los compases por canción van de 4 a 32")
    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    bib = Biblioteca_DJ(cfg, perfil)
    try:
        fichas = list({f["id"]: f for f in (buscar(bib.fichas, x) for x in textos)}.values())
    except ValueError as e:
        raise ErrorEdit(str(e)) from None
    if not cb["canciones"][0] <= len(fichas) <= cb["canciones"][1]:
        raise ErrorEdit(f"Elige de {cb['canciones'][0]} a {cb['canciones'][1]} canciones distintas")
    base, bpm = elegir_base(cfg, bib, ritmo, fichas)
    beat = int(round(60 * FS / bpm))          # en muestras enteras: la base nunca se corre
    bpm = 60 * FS / beat
    avisar(f"Base: {base.cancion.nombre}, {base.compases} compases a {bpm:.1f} BPM")

    descartadas, opciones = [], {}
    fuera = lambda nombre, motivo: (descartadas.append({"nombre": nombre, "motivo": motivo}), avisar(f"  Fuera {nombre}: {motivo}"))
    for f, r in zip(fichas, cambios(bpm, [f["bpm"] for f in fichas])[0]):
        if abs(r) > reglas["tempo_max"]:
            fuera(Path(f["ruta"]).stem, f"va a {f['bpm']:.0f} BPM y la base a {bpm:.0f}: habría que cambiarla {abs(r) * 100:.0f} % y el máximo es {reglas['tempo_max'] * 100:.0f} %")
            continue
        c = bib.cargar(f, bpm)
        if not c.confiable:
            fuera(c.nombre, "su ritmo no se detectó con seguridad")
            continue
        tramos, motivo = tramos_cancion(c, bpm, maximo, cfg)
        if tramos:   # un intento por cada coro distinto
            opciones[c.id] = list({x.beat: x for x in tramos[::-1]}.values())[::-1][: cb["intentos"]]
        else:
            fuera(c.nombre, motivo)

    def alcanza(n: int) -> None:
        if n < 2:
            raise ErrorEdit(f"{'Queda 1 canción' if n else 'No queda ninguna canción'} y hacen falta 2 para un edit", descartadas)

    alcanza(len(opciones))

    ps = sorted((x[0] for x in opciones.values()), key=lambda p: p.energia)   # de menos a más energía
    afinar(ps, reglas["semitonos_max"], cb["castigo_semitono"])
    from dj_auto.analisis.beats import DetectorBeats

    detector = detector or DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
    preparar_base(base, ps[0], beat, cfg)
    listas = []
    for p in ps:
        motivo = ""
        for q in opciones[p.cancion.id]:
            q.semitonos = p.semitonos
            motivo = probar(q, base, beat, detector, cfg)
            if not motivo:
                listas.append(q)
                avisar(f"  {q.cancion.nombre}: coro de {q.largo // 4} compases, a {q.separacion} ms de la base")
                break
            avisar(f"  {q.cancion.nombre}: un coro no sirve, {motivo}")
        else:
            fuera(p.cancion.nombre, motivo)
        p.cancion.soltar()
    ps, rotas = listas, []
    igualar_volumen(base, ps)

    # Si una versión rompe una regla se prueba otra con distintos remates; una canción fuera de beat sale
    for vuelta in range(cb["versiones"]):
        alcanza(len(ps))
        r = armar(base, ps, beat, np.random.default_rng([semilla, vuelta]), detector, cfg)
        malas = [p for p in ps if not p.separacion <= reglas["separacion_ms"]]
        for p in malas:
            fuera(p.cancion.nombre, f"en el audio final sus golpes quedan a {p.separacion} ms de la base")
        ps, rotas = [p for p in ps if not any(p is q for q in malas)], r["medidas"].pop("rotas")
        if not malas and not rotas:
            break
        avisar(f"  Versión {vuelta + 1} descartada: {'; '.join(rotas) or 'una canción fuera de beat'}")
    else:
        raise ErrorEdit("Ninguna versión cumplió las reglas: " + "; ".join(rotas), descartadas)

    if salida is None:
        corto = lambda x: re.sub(r"[^\w-]+", "-", x.split(" - ")[-1]).strip("-")[:18]
        salida = carpeta(cfg, "salidas") / "edits" / ("-".join([corto(ritmo), *(corto(p.cancion.nombre) for p in ps)]) + f"__s{semilla}.wav")
    ruta, archivos, aviso = exportar(r["audio"], Path(salida), cb["formatos"])
    seg = lambda b: round(b * beat / FS, 2)
    hora = lambda c, b: f"{int(c.huella['tiempos'][b] // 60)}:{c.huella['tiempos'][b] % 60:04.1f}"
    reporte = {
        "ritmo": ritmo, "semilla": semilla, "bpm": round(bpm, 2), "duracion_s": round(len(r["audio"]) / FS, 1), "archivos": archivos, "aviso": aviso,
        "base": {"nombre": base.cancion.nombre, "desde": hora(base.cancion, base.beat), "compases": base.compases, "nota": round(base.nota, 3),
                 "semitonos_bajo": base.semitonos, **{k: round(x, 3) for k, x in base.datos.items()}},
        "canciones": [{"id": p.cancion.id, "nombre": p.cancion.nombre, "genero": p.cancion.genero, "coro": [hora(p.cancion, p.beat), hora(p.cancion, p.beat + p.largo)],
                       "en_edit": [seg(p.inicio + min(0, p.entra)), seg(p.inicio), seg(p.inicio + p.largo)], "compases": p.largo // 4,
                       "tono": _tono(p.cancion.huella), "suena_en": _tono(p.cancion.huella, p.semitonos), "semitonos": p.semitonos,
                       "estirado": round(p.estirado, 3), "separacion_ms": p.separacion, "con_voz": round(p.canta, 2), **p.detalle} for p in ps],
        "descartadas": descartadas, "medidas": r["medidas"], "notas": r["notas"], "segundos": round(time.perf_counter() - t0, 1),
        "falta": "Medido por el programa. Falta escucharlo.",
    }
    Path(archivos[0]).with_suffix(".json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1, default=_simple), "utf-8")
    avisar(f"{len(ps)} canciones, {reporte['duracion_s']:.0f} s en {ruta} ({reporte['segundos']:.0f} s de trabajo)")
    return ruta, reporte


def preparar_base(base: Base, primera: Tramo, beat: int, cfg: dict) -> None:
    """Corta la vuelta y decide si su bajo puede sonar en el intro: solo si se lleva con la primera canción."""
    c, k, n = base.cancion, base.beat, 4 * base.compases
    croma = c.huella["croma"][k: k + n].mean(0)
    # La primera ya está transpuesta: el bajo de la base se mueve hacia ella
    tono, m = primera.cancion.huella["tono"], cfg["reglas"]["semitonos_max"]
    va = {g: parecido(np.roll(primera.croma, primera.semitonos), ((tono[0] + primera.semitonos) % 12, tono[1]), croma, c.huella["tono"], g) for g in range(-m, m + 1)}
    base.semitonos = max(va, key=lambda g: va[g] - cfg["con_base"]["castigo_semitono"] * abs(g))
    bateria = colocar(c, k - 1, k + n + 1, beat, 0, cfg, slice(BATERIA, BATERIA + 1))
    bajo = colocar(c, k - 1, k + n + 1, beat, base.semitonos, cfg, slice(BAJO, BAJO + 1))
    # La canción completa sirve para saber cuánto pesa su batería frente al resto
    a, b = (int(c.huella["tiempos"][x] * FS) for x in (k, k + n))
    base.datos |= {"bajo": float(va[base.semitonos] >= cfg["con_base"]["armonia_minima"]), "bajo_ref": float(np.percentile(c.huella["db"][:, BAJO], 75)),
                   "bateria_db": lufs(c.capas[BATERIA, a:b], FS) - lufs(c.capas[BAJO:, a:b].sum(0), FS)}
    base.loop = np.concatenate([bateria, bajo])
    c.soltar()


def igualar_volumen(base: Base, ps: list[Tramo]) -> None:
    """Todas las canciones igual de fuertes, y la batería de la base con el peso típico que tenía en las originales."""
    pesos, zona = [base.datos["bateria_db"]], lambda p: slice(p.cero, p.cero + (p.capas.shape[1] - 2 * p.cero))
    for p in ps:
        propio = lufs(p.capas[BAJO:, zona(p)].sum(0), FS)
        pesos.append(lufs(p.capas[BATERIA, zona(p)], FS) - propio)
        p.ganancia = float(10 ** ((-20 - propio) / 20))
    db = float(np.clip(np.median(pesos), -9, 0))
    sube = -20 + db - lufs(base.loop[0], FS)
    base.loop = base.loop * np.float32(10 ** (sube / 20))
    base.datos |= {"bateria_db": db, "bajo_ref": base.datos["bajo_ref"] + sube}
