"""Zonas cantadas, frases y silencios a partir de la capa de voz."""

from __future__ import annotations

import numpy as np

CUADRO_S = 0.01


def nivel_db(voz: np.ndarray, fs: int) -> np.ndarray:
    """Volumen de la voz cada 10 ms, con ventana de 30 ms."""
    x = voz.mean(1) if voz.ndim == 2 else voz
    suma = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    centros = np.arange(0, len(x), CUADRO_S * fs)
    a = np.clip((centros - 0.015 * fs).astype(int), 0, len(x))
    b = np.clip((centros + 0.015 * fs).astype(int), 0, len(x))
    return 10 * np.log10(np.maximum(1e-10, (suma[b] - suma[a]) / np.maximum(1, b - a)))


def umbral(db: np.ndarray, cfg: dict) -> float:
    fuerte = db[db > cfg["voz_minimo_db"]]
    if len(fuerte) < 50:
        return 0.0
    return max(cfg["voz_minimo_db"], float(np.percentile(fuerte, 95)) - cfg["voz_bajo_pico_db"])


def tramos(activa: np.ndarray) -> np.ndarray:
    d = np.diff(np.concatenate([[0], activa.astype(int), [0]]))
    return np.stack([np.flatnonzero(d == 1), np.flatnonzero(d == -1)], 1)


def limpiar(activa: np.ndarray, cfg: dict) -> np.ndarray:
    """Une huecos cortos dentro de una palabra y borra ruidos sueltos."""
    y = activa.copy()
    for a, b in tramos(~y):
        if a > 0 and b < len(y) and (b - a) * CUADRO_S < cfg["voz_unir_huecos_s"]:
            y[a:b] = True
    for a, b in tramos(y):
        if (b - a) * CUADRO_S < cfg["voz_minima_s"]:
            y[a:b] = False
    return y


def frases(activa: np.ndarray, cfg: dict) -> np.ndarray:
    """Inicio y fin en segundos de cada frase cantada."""
    t = tramos(activa) * CUADRO_S
    if len(t) == 0:
        return np.zeros((0, 2))
    corte = np.flatnonzero(t[1:, 0] - t[:-1, 1] >= cfg["frase_silencio_s"])
    return np.stack([t[np.r_[0, corte + 1], 0], t[np.r_[corte, len(t) - 1], 1]], 1)


def en_frase(frases_: np.ndarray, tiempos: np.ndarray, margen: float = 0.06) -> np.ndarray:
    """True si cortar en ese instante parte una frase. El margen perdona el borde de una sílaba."""
    t = np.asarray(tiempos, float)
    if len(frases_) == 0:
        return np.zeros(len(t), bool)
    return ((frases_[None, :, 0] + margen < t[:, None]) & (t[:, None] < frases_[None, :, 1] - margen)).any(1)


def como_se_oyen(tramos: np.ndarray, beat: float) -> np.ndarray:
    """Une tramos cantados en frases como las oye una persona: una respiración no parte la frase.

    Regla de DJustify: la frase termina si la voz calla un cuarto de beat y la nota siguiente llega más de 1,5 beats
    después de la última. Sin notas sueltas, la última sílaba de cada tramo se toma de medio beat. `beat` va en las
    mismas unidades que los tramos.
    """
    t = np.asarray(tramos, float).reshape(-1, 2)
    if len(t) < 2:
        return t
    corte = np.flatnonzero((t[1:, 0] - t[:-1, 1] >= 0.25 * beat) & (t[1:, 0] - np.maximum(t[:-1, 0], t[:-1, 1] - 0.5 * beat) > 1.5 * beat))
    return np.stack([t[np.r_[0, corte + 1], 0], t[np.r_[corte, len(t) - 1], 1]], 1)
