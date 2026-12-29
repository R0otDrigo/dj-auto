"""La pantalla de entrenar: suenan solo las uniones, una tras otra, y cada voto pasa a la siguiente.

Un hilo arma uniones y deja un par listas; otro las toca. Mientras no hay ninguna se entrega silencio: el sonido sigue abierto y la que
llegue entra enseguida. Hacia afuera se parece a `Vivo`: el servicio y la ventana los tratan igual.
"""

from __future__ import annotations

import gc
import queue
import threading
import time
from collections import deque

import numpy as np

from dj_auto.motor import ondas
from dj_auto.motor.estirar import FS
from dj_auto.motor.vivo import Calificable

AJUSTES = {"listas": 2, "por_guardar": 4, "bloque": 2048}


class Practica(Calificable):
    def __init__(self, cfg: dict, uniones, salida, avisar=print, evento=None):
        """`uniones(seguir)`: entrega `entrenar.Union` hasta que `seguir()` diga que no."""
        self.cfg, self.uniones, self.salida, self.avisar, self.evento = cfg, uniones, salida, avisar, evento or (lambda tipo, **datos: None)
        self.ajustes = AJUSTES | (cfg.get("entrenar") or {})
        self.sesion = time.strftime("practica-%Y%m%d-%H%M%S")
        self.cola: queue.Queue = queue.Queue(self.ajustes["listas"])
        self.pasos: list[dict] = []              # las que ya empezaron a sonar
        self.por_guardar: dict[int, tuple] = {}
        self.actual, self.en = None, 0           # la que se está entregando y su muestra
        self.entregado = 0
        self.fotos: deque = deque(maxlen=1200)   # (muestra de la sesión, número de unión, muestra en ella)
        self.saltar = self.volver = self.agotada = False
        self.fin = threading.Event()

    # Mandos

    def siguiente(self) -> None:
        self.saltar = True

    def repetir(self) -> None:
        self.volver = True

    def pausar(self, si: bool) -> None:
        self.salida.pausar(si)

    def volumen(self, v: float) -> None:
        self.salida.volumen(v)

    def calificar(self, buena: bool, numero: int | None = None, comentario: str = "", muy: bool = False) -> bool:
        """El primer voto de la que suena pasa a la siguiente. Un comentario agregado después no salta nada."""
        n = numero or self._sonadas()
        nuevo = 1 <= n <= len(self.pasos) and "voto" not in self.pasos[n - 1]
        if not super().calificar(buena, n, comentario, muy):
            return False
        if nuevo and n == len(self.pasos):
            self.saltar = True
        return True

    def salir(self, segundos: float | None = None) -> None:
        self.fin.set()
        self.salida.apagar(0.5 if segundos is None else segundos)

    def arrancar(self) -> None:
        self.toca = threading.Thread(target=self._tocar, name="tocar", daemon=True)
        self.calcula = threading.Thread(target=self._calcular, name="calcular", daemon=True)
        self.toca.start()
        self.calcula.start()

    # Qué se oye

    def _oyendo(self) -> tuple[int, int]:
        """Número de la unión que se oye y su muestra. 0 si todavía no suena ninguna."""
        ahora = self.entregado - int(self.salida.atraso() * FS)
        en, n, pos = next((f for f in reversed(list(self.fotos)) if f[0] <= ahora), (0, 0, 0))
        return n, pos + max(0, ahora - en) if n else 0

    def _sonadas(self) -> int:
        """La última que se oyó lo suficiente para opinar: cuando el cambio terminó."""
        n, pos = self._oyendo()
        if n and pos / FS >= self.pasos[n - 1]["medidas"]["fin_s"]:
            self.pasos[n - 1]["oida"] = True      # si la repite, puede votar sin esperar otra vez
        return max((k for k, p in enumerate(self.pasos, 1) if p.get("oida")), default=0)

    def estado(self) -> dict:
        self._sonadas()
        n, pos = self._oyendo()
        listas = self.cola.qsize()
        r = {"cancion": {}, "posicion": 0.0, "duracion": 0.0, "proxima": None, "mezcla": None, "platos": [], "pedidos": [], "ruta": [], "votar": None, "calculando": not self.agotada,
             "apurado": False, "transiciones": len(self.pasos), "practica": {"numero": n, "listas": listas, "espera": False, "agotada": self.agotada and not listas and self.actual is None}}
        # Al votar, la pantalla no espera a que se vacíe el sonido: enseguida muestra lo que viene
        u = self.actual
        if not n or u is None or n < len(self.pasos):
            return r
        p, s, total = self.pasos[n - 1], pos / FS, len(u.audio) / FS
        m = p["medidas"]
        dato = lambda k: {"id": p["ids"][k], "nombre": p["ab"[k]], "genero": p["generos"][k]}
        r |= {"cancion": dato(int(s >= m["entrada_s"])), "posicion": round(min(s, total), 2), "duracion": round(total, 2)}
        if s < m["inicio_s"]:
            r["proxima"] = dato(1) | {"tecnica": p["tecnica"], "faltan": round(m["inicio_s"] - s, 1), "pedido": False}
        elif s < m["fin_s"]:
            r["mezcla"] = {"a": dato(1), "de": dato(0), "tecnica": p["tecnica"], "avance": round((s - m["inicio_s"]) / max(0.1, m["fin_s"] - m["inicio_s"]), 3)}
        if hasattr(u.a, "huella"):
            dura = lambda c: float(c.huella["duracion"])
            r["platos"] = ondas.platos(dato(0), dato(1), *ondas.mapas(u.a, u.paso, self.cfg["motor"]), u.desde + min(pos, len(u.audio)),
                                       u.desde + round(m["inicio_s"] * FS), u.desde + round(m["fin_s"] * FS), dura(u.a), dura(u.b))
        r["practica"]["espera"] = s >= total
        if p.get("oida") and "voto" not in p:
            r["votar"] = {"numero": n, "a": p["a"], "b": p["b"], "tecnica": p["tecnica"]}
        return r

    # Hilo que toca

    def _tomar(self) -> bool:
        try:
            u = self.cola.get_nowait()
        except queue.Empty:
            return False
        self.pasos.append(dict(u.dato))
        n = len(self.pasos)
        self.por_guardar[n] = u.a, u.paso, 1.0
        self.por_guardar.pop(n - self.ajustes["por_guardar"], None)
        self.actual, self.en = u, 0
        self.avisar(f"  {n}. {u.dato['a']} > {u.dato['b']} ({u.dato['tecnica']})")
        return True

    def _tocar(self) -> None:
        nada = np.zeros((self.ajustes["bloque"], 2), np.float32)
        try:
            while not self.fin.is_set():
                if self.saltar or self.volver:
                    if self.actual is not None:
                        self.salida.vaciar()
                        self.actual, self.en = (None, 0) if self.saltar else (self.actual, 0)
                    self.saltar = self.volver = False
                if self.actual is None:
                    self._tomar()
                x = nada
                self.fotos.append((self.entregado, len(self.pasos) if self.actual else 0, self.en))
                if self.actual is not None:
                    trozo = self.actual.audio[self.en: self.en + len(nada)]
                    if len(trozo):
                        x = np.concatenate([trozo, nada[len(trozo):]]) if len(trozo) < len(nada) else trozo
                    self.en += len(nada)
                self.salida.escribir(x)
                self.entregado += len(x)
            self.salida.cerrar()
        except Exception as x:
            self.avisar(f"  La salida de audio falló y no se pudo recuperar: {x}")
            self.evento("error", codigo="sin_sonido", texto=str(x))
        finally:
            self.fin.set()

    # Hilo que arma

    def _calcular(self) -> None:
        try:
            for u in self.uniones(lambda: not self.fin.is_set()):
                while not self.fin.is_set():
                    try:
                        self.cola.put(u, timeout=0.3)
                        break
                    except queue.Full:
                        pass
                u = None
                if self.fin.is_set():
                    return
                gc.collect()
        except Exception as x:
            import traceback

            traceback.print_exc()
            self.evento("advertencia", codigo="no_entrena", texto=f"{type(x).__name__}: {x}")
        finally:
            self.agotada = True
