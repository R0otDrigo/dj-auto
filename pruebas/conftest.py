"""Señales sintéticas con beat, tempo y primer tiempo conocidos."""

import copy

import numpy as np
import pytest

from dj_auto import config

FS = 44100


def cancion_sintetica(intervalos, inicio=0.5, fs=FS):
    """Bombo en cada beat, caja en 2 y 4, y bajo y acorde nuevos en cada 1."""
    tiempos = inicio + np.concatenate([[0], np.cumsum(intervalos)])
    x = np.zeros(int((tiempos[-1] + 2) * fs))
    azar = np.random.default_rng(1)

    def poner(t, onda):
        i = int(round(t * fs))
        fin = min(len(x), i + len(onda))
        x[i:fin] += onda[: fin - i]

    s = np.arange(int(0.18 * fs)) / fs
    bombo = np.sin(2 * np.pi * (55 * s + 4 * (1 - np.exp(-s * 40)))) * np.exp(-s * 22)
    caja = azar.normal(size=len(s)) * np.exp(-s * 35) * 0.35
    raices = [110.0, 87.31, 130.81, 98.0]
    for n, t in enumerate(tiempos):
        poner(t, bombo * (0.8 if n % 4 == 0 else 0.55))
        if n % 4 in (1, 3):
            poner(t, caja)
        if n % 4 == 0 and n + 4 < len(tiempos):
            largo = np.arange(int((tiempos[n + 4] - t) * fs)) / fs
            raiz = raices[(n // 4) % 4]
            nota = sum(np.sin(2 * np.pi * raiz * k * largo) for k in (1, 2, 2.5, 3)) * 0.08
            poner(t, nota * np.exp(-largo * 0.8) * np.minimum(1, largo * 200))
    x = 0.8 * x / np.abs(x).max()
    return np.stack([x, x], 1).astype(np.float32), tiempos


@pytest.fixture
def cfg(tmp_path):
    c = copy.deepcopy(config.cargar())
    for nombre in ("musica", "biblioteca", "salidas"):
        c["rutas"][nombre] = str(tmp_path / nombre)
    (tmp_path / "musica").mkdir()
    return c
