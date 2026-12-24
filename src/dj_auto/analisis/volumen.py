"""Volumen percibido según ITU-R BS.1770."""

from __future__ import annotations

import numpy as np
from scipy.signal import lfilter


def ponderar(x: np.ndarray, fs: int) -> np.ndarray:
    """Filtro K: realce de agudos y recorte de subgraves."""
    w0, q, g = 2 * np.pi * 1681.974450955533, 0.7071752369554196, 10 ** (3.999843853973347 / 20)
    k = np.tan(w0 / (2 * fs))
    vb = g ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    b = np.array([g + vb * k / q + k * k, 2 * (k * k - g), g - vb * k / q + k * k]) / a0
    a = np.array([1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0])
    y = lfilter(b, a, x, axis=0)
    k, q = np.tan(np.pi * 38.13547087602444 / fs), 0.5003270373238773
    a0 = 1 + k / q + k * k
    return lfilter([1, -2, 1], [1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0], y, axis=0)


def lufs(x: np.ndarray, fs: int, ponderada: np.ndarray | None = None) -> float:
    """Volumen integrado con compuertas de -70 LUFS y -10 LU. `ponderada`: la misma señal ya filtrada, para no repetir el trabajo."""
    y = (ponderar(x, fs) if ponderada is None else ponderada) ** 2
    n, paso = int(0.4 * fs), int(0.1 * fs)
    if len(y) < n:
        return nivel(y)
    suma = np.vstack([np.zeros((1, y.shape[1])), np.cumsum(y, 0, dtype=np.float64)])
    inicios = np.arange(0, len(y) - n + 1, paso)
    p = ((suma[inicios + n] - suma[inicios]) / n).sum(1)
    p = p[p > 10 ** ((-70 + 0.691) / 10)]
    if len(p) == 0:
        return -70.0
    p = p[p > p.mean() / 10]
    return float(-0.691 + 10 * np.log10(p.mean()))


def nivel(cuadrado_ponderado: np.ndarray) -> float:
    """Volumen de un tramo ya ponderado y elevado al cuadrado."""
    return float(-0.691 + 10 * np.log10(max(1e-7, cuadrado_ponderado.mean(0).sum())))
