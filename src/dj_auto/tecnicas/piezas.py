"""Piezas sueltas que la transición inventada combina: subidas, frenos, repeticiones y ecos. No es una técnica."""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt

from dj_auto.motor.estirar import FS
from dj_auto.tecnicas.base import sin_graves


def _bordes(n: int, dura: float = 0.004) -> np.ndarray:
    k = np.arange(n)
    return np.minimum(1, np.minimum(k, k[::-1]) / (dura * FS)).astype(np.float32)[:, None]


def subida(largo: int, nivel: float, azar) -> np.ndarray:
    """Ruido que sube y se abre: avisa que viene algo grande. `nivel`: fuerza al final."""
    x = azar.normal(0, 1, (largo, 2)).astype(np.float32)
    s, y = np.linspace(0, 1, largo, dtype=np.float32), np.zeros((largo, 2), np.float32)
    cortes = (500, 1200, 2800, 6000)
    lugar = s * (len(cortes) - 1)
    for k, c in enumerate(cortes):
        peso = np.clip(1 - np.abs(lugar - k), 0, 1)
        y += sosfilt(butter(2, (c, min(3 * c, 18000)), "bandpass", fs=FS, output="sos"), x, axis=0).astype(np.float32) * peso[:, None]
    y *= (s ** 2)[:, None]
    fuerza = float(np.sqrt((y[-largo // 4:] ** 2).mean())) + 1e-9
    return y * (nivel / fuerza) * _bordes(largo)


def freno(x: np.ndarray, desde: int, hasta: int) -> None:
    """La canción se detiene como un disco entre las dos muestras. Cambia `x` en su lugar."""
    n = hasta - desde
    s = np.arange(n) / n
    lugar = desde + n * (s - s ** 2 / 2)   # la velocidad baja de 1 a 0
    k = lugar.astype(int)
    r = (lugar - k).astype(np.float32)[:, None]
    x[desde:hasta] = (x[k] * (1 - r) + x[np.minimum(k + 1, len(x) - 1)] * r) * np.minimum(1, 4 * (1 - s)).astype(np.float32)[:, None]


def repeticion(fuente: np.ndarray, beat: float, veces=(1, 1, 0.5, 0.5, 0.25, 0.25, 0.25, 0.25)) -> np.ndarray:
    """El comienzo de `fuente` repetido cada vez más corto y más fuerte."""
    total, salida, suma = sum(veces), np.zeros((int(round(sum(veces) * beat)), 2), np.float32), 0.0
    for v in veces:
        p, suma = int(round(suma * beat)), suma + v
        n = min(int(round(suma * beat)), len(salida)) - p
        n = min(n, len(fuente))
        salida[p: p + n] = fuente[:n] * _bordes(n) * np.float32(0.45 + 0.45 * suma / total)
    return salida


def eco(x: np.ndarray, hasta: int, beat: float, veces: int = 4) -> None:
    """Lo último que sonó antes de `hasta` se repite en cada beat, más suave. Cambia `x` en su lugar."""
    n = int(beat)
    palabra = x[max(0, hasta - n): hasta] * _bordes(min(n, hasta), 0.01)
    palabra = sin_graves(palabra, 200) if len(palabra) > 100 else palabra
    for k in range(1, veces + 1):
        p = hasta + int(round((k - 1) * beat))
        q = min(len(x), p + len(palabra))
        if q > p:
            x[p:q] += palabra[: q - p] * np.float32(0.55 ** k)


def mejor_vuelta(h: dict, k: int, opciones=(16, 8, 24)) -> int:
    """Cuántos beats antes de `k` empiezan los dos compases que mejor sirven de base: con fuerza y sin adornos.

    El último par suele traer un redoble de cierre, por eso solo se usa si los otros son más flojos.
    """
    golpe = 10 ** (h["db"][:, :2] / 10)
    fuerza = {n: float(golpe[k - n: k - n + 8, 0].mean()) for n in opciones if k - n >= 0}
    if not fuerza:
        return 0
    return next(n for n in opciones if n in fuerza and fuerza[n] >= 0.5 * max(fuerza.values()))


def base_del_coro(a, k: int, n: int, rejilla: np.ndarray, x: np.ndarray, error_ms: float) -> None:
    """Pone en los dos primeros compases del puente la batería y el bajo que sonaban `n` beats antes, ya a su tempo."""
    from dj_auto.motor.estirar import deformar

    orig = a.huella["tiempos"][k - n: k - n + 9] * FS
    corte = max(0, int(orig[0]) - FS)
    y = deformar(a.capas[:2, corte: int(orig[-1]) + FS].transpose(0, 2, 1).reshape(4, -1), orig - corte, rejilla[:9] - rejilla[0], error_ms)
    p, borde = int(round(rejilla[0])), int(0.004 * FS)
    q = min(x.shape[1], p + y.shape[1], int(round(rejilla[8])) + borde)
    sube = np.minimum(1, np.arange(q - p) / borde).astype(np.float32)[None, :, None]
    x[:, p:q] = y[:, : q - p].reshape(2, 2, -1).transpose(0, 2, 1) * sube + x[:, p:q] * (1 - sube)


def base_en_vuelta(x: np.ndarray, marcas: np.ndarray, compases: int, puente: int) -> None:
    """Los primeros compases del puente se repiten hasta el final: la base no cambia ni se cae. Cambia `x` en su lugar."""
    borde = int(0.004 * FS)
    copia = x[:, marcas[0]: marcas[compases] + borde].copy()
    for c in range(compases, puente):
        p, q = int(marcas[c]), int(marcas[c + 1])
        i = int(marcas[c % compases] - marcas[0])
        trozo = copia[:, i: i + q - p]
        n = trozo.shape[1]
        sube = np.minimum(1, np.arange(n) / borde).astype(np.float32)[None, :, None]
        x[:, p: p + n] = trozo * sube + x[:, p: p + n] * (1 - sube)
        if p + n < q:
            x[:, p + n: q] = 0
