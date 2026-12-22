"""WAV de control: un clic en cada beat y otro más agudo en el primer tiempo."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf


def _clic(hz: float, cfg: dict, frecuencia: int) -> np.ndarray:
    n = int(frecuencia * cfg["duracion_ms"] / 1000)
    t = np.arange(n) / frecuencia
    return cfg["volumen_clic"] * np.sin(2 * np.pi * hz * t) * np.exp(-t * 5000 / cfg["duracion_ms"])


def mezclar(audio: np.ndarray, tiempos, unos, cfg: dict, frecuencia: int) -> np.ndarray:
    pico = max(1.0, float(np.abs(audio).max()))
    salida = audio * (cfg["volumen_musica"] / pico)
    normal = _clic(cfg["frecuencia_beat_hz"], cfg, frecuencia)
    agudo = _clic(cfg["frecuencia_uno_hz"], cfg, frecuencia)
    for t, uno in zip(tiempos, unos):
        i = int(round(t * frecuencia))
        if 0 <= i < len(salida):
            c = agudo if uno else normal
            fin = min(len(salida), i + len(c))
            salida[i:fin] += c[: fin - i, None]
    return np.clip(salida, -1, 1)


def guardar(ruta: Path, audio: np.ndarray, tiempos, unos, cfg: dict, frecuencia: int) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    sf.write(ruta, mezclar(audio, tiempos, unos, cfg, frecuencia), frecuencia, subtype="PCM_16")
