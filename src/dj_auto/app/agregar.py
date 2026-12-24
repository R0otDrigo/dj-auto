"""Prepara música nueva en un proceso aparte, despacio y sin estorbar a la que suena. Solo lee los archivos originales.

Cuenta su avance en líneas JSON: revisando, progreso (con la etapa), espera, y fin con los errores.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from dj_auto import ajustes, canal, config


def pendientes(cfg: dict, archivos: list, avisar=lambda n, total: None) -> tuple[list, list]:
    """Separa las canciones que ya están listas de las que faltan."""
    from dj_auto import audio
    from dj_auto.ficha import Biblioteca
    from dj_auto.ficha import sirve
    from dj_auto.proceso import version_analisis

    base = config.carpeta(cfg, "biblioteca")
    b, listas, faltan = Biblioteca(base), [], []
    versiones = {version_analisis(cfg, p["modelo_beats"]) for p in cfg["perfiles"].values()}
    for n, x in enumerate(archivos, 1):
        avisar(n, len(archivos))
        try:
            id = audio.huella_archivo(x[0])
            f = b.leer(id)
            (listas if f and f["modelo"] in versiones and sirve(base / id) else faltan).append(x)
        except OSError:
            faltan.append(x)   # al analizarla se explica el problema
    return listas, faltan


def ceder_el_paso(cfg: dict, con_torch: bool = True) -> None:
    """Prioridad baja y solo los últimos núcleos: los primeros quedan para la música y la ventana."""
    import psutil

    yo, n = psutil.Process(), cfg["app"]["hilos_agregar"]
    if hasattr(psutil, "IDLE_PRIORITY_CLASS"):
        yo.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    nucleos = yo.cpu_affinity()
    if len(nucleos) > n:
        yo.cpu_affinity(nucleos[-n:])
    os.environ["DJ_AUTO_UN_PROCESO"] = "1"
    if con_torch:
        import torch

        torch.set_num_threads(min(n, len(nucleos)))


class Memoria:
    """Sin memoria libre, Windows se traba. Antes de cada canción se espera; en plena canción, se corta."""

    def __init__(self, cfg: dict, emitir):
        import psutil

        self.libre = lambda: psutil.virtual_memory().available / 2**30
        total = psutil.virtual_memory().total / 2**30
        # En una PC con poca memoria los límites bajan en proporción: si no, nunca empezaría
        self.pide, self.minima, self.emitir = min(cfg["app"]["ram_agregar_gb"], 0.3 * total), min(cfg["app"]["ram_minima_gb"], 0.12 * total), emitir
        threading.Thread(target=self._mirar, daemon=True).start()

    def esperar(self) -> None:
        while self.libre() < self.pide:
            self.emitir("espera")
            time.sleep(3)

    def _mirar(self) -> None:
        while True:
            if self.libre() < self.minima:
                self.emitir("fin", motivo="memoria", errores=[])
                self.emitir.vaciar()
                os._exit(3)
            time.sleep(0.3)


def correr(padre: int | None = None) -> None:
    _, salida = canal.abrir("agregar")
    canal.atar_hijos()
    if padre:
        canal.seguir_a(padre, lambda: os._exit(0))
    emitir = canal.Canal(salida, lambda: os._exit(0))
    cfg = config.cargar()
    puestos = ajustes.aplicar(cfg)
    try:
        ceder_el_paso(cfg)
        from dj_auto.analisis import estructura, palabras
        from dj_auto.ficha import Biblioteca
        from dj_auto.proceso import analizar, reunir

        memoria = Memoria(cfg, emitir)
        todas = reunir(cfg, puestos["fuentes"])
        todas.sort(key=lambda x: x[2] is None)   # primero lo que la persona acaba de elegir
        listas, faltan = pendientes(cfg, todas, lambda n, total: n % 10 and n < total or emitir("revisando", n=n, total=total))
        analizar(cfg, archivos=listas) if listas else None   # solo actualiza carpeta y género
        inicio, hechas = time.monotonic(), 0

        def paso(n, total, ruta, etapa):
            nonlocal hechas
            if etapa == "ritmo":
                memoria.esperar()
            hechas = n if etapa == "lista" else hechas
            resta = (time.monotonic() - inicio) / hechas * (total - hechas) if hechas else None
            emitir("progreso", n=n, total=total, hechas=hechas, cancion=Path(ruta).stem, etapa=etapa, faltan_s=resta)

        r = analizar(cfg, archivos=faltan, completa=True, paso=paso) if faltan else {"errores": []}
        nuevas = len(faltan) - len(r["errores"])
        if nuevas:
            emitir("progreso", n=len(faltan), total=len(faltan), hechas=len(faltan), cancion="", etapa="coros", faltan_s=None)
            memoria.esperar()
            fichas = Biblioteca(config.carpeta(cfg, "biblioteca")).todas()
            estructura.completar(cfg, fichas)
            memoria.esperar()
            palabras.completar(cfg, fichas)
        emitir("fin", motivo="listo", nuevas=nuevas, ya=len(listas), errores=[{"cancion": Path(a).stem, "texto": t} for a, t in r["errores"]])
    except Exception as x:
        import traceback

        traceback.print_exc()
        emitir("fin", motivo="error", texto=f"{type(x).__name__}: {x}", errores=[])
    emitir.vaciar(5)
    os._exit(0)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--padre", type=int)
    correr(p.parse_args().padre)
