import os
import sys


def cache_propia(entorno, orden: list[str]) -> None:
    """Una carpeta de caché de Numba por tipo de proceso: si el motor y "Agregar música" escriben a la vez en la misma, se daña y se cierran de golpe."""
    if not (raiz := entorno.get("DJ_AUTO_NUMBA") or entorno.get("NUMBA_CACHE_DIR")):
        return
    entorno["DJ_AUTO_NUMBA"] = raiz      # los procesos que este abra parten de aquí, no de la carpeta de su padre
    modulo = orden[orden.index("-m") + 1] if "-m" in orden[:-1] else "programa"
    entorno["NUMBA_CACHE_DIR"] = os.path.join(raiz, modulo.rsplit(".", 1)[-1])


cache_propia(os.environ, sys.orig_argv)     # antes de que alguien importe Numba
