"""Beats, primer tiempo del compás, tempo y confianza."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from dj_auto.analisis.decodificar import decodificar
from dj_auto.config import Perfil

CUADROS_POR_S = 50  # resolución del modelo: un cuadro cada 20 ms


@dataclass
class Beats:
    tiempos: np.ndarray        # segundos
    unos: np.ndarray           # True donde el beat es el primer tiempo
    confianza_beat: float
    confianza_uno: float
    tolerancia: float = 0.12   # el detector pasa el valor de config.yaml

    @property
    def bpm(self) -> float:
        return 60 / _intervalo_tipico(np.diff(self.tiempos), self.tolerancia) if len(self.tiempos) > 1 else 0.0

    def mapa_tempo(self, ventana: int = 16) -> np.ndarray:
        """BPM local en cada beat, con mediana móvil para ignorar errores sueltos."""
        if len(self.tiempos) < 2:
            return np.zeros(len(self.tiempos))
        intervalos = np.diff(self.tiempos)
        intervalos = np.append(intervalos, intervalos[-1])
        medio = max(1, ventana // 2)
        return np.array([
            60 / _intervalo_tipico(intervalos[max(0, i - medio): i + medio + 1], self.tolerancia)
            for i in range(len(intervalos))
        ])


def _intervalo_tipico(x: np.ndarray, tolerancia: float) -> float:
    """Promedio de los intervalos cercanos a la mediana: preciso y sin efecto de beats perdidos."""
    mediana = np.median(x)
    cercanos = x[np.abs(x - mediana) <= tolerancia * mediana]
    # Con un número par de valores la mediana puede quedar entre dos grupos, sin nadie cerca
    return float(cercanos.mean() if len(cercanos) else mediana)


def _sigmoide(x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(x, -50, 50)))


def refinar(tiempos: np.ndarray, logits: np.ndarray) -> np.ndarray:
    """Ajusta una parábola al pico para ubicarlo entre dos cuadros de 20 ms."""
    salida = np.array(tiempos, dtype=float)
    for n, t in enumerate(tiempos):
        i = int(round(t * CUADROS_POR_S))
        if not 0 < i < len(logits) - 1:
            continue
        a, b, c = _sigmoide(logits[i - 1: i + 2])
        curva = a - 2 * b + c
        if curva < 0:
            salida[n] = (i + np.clip(0.5 * (a - c) / curva, -0.5, 0.5)) / CUADROS_POR_S
    return salida


class DetectorBeats:
    def __init__(self, perfil: Perfil, carpeta_modelos: Path, cfg: dict):
        import torch
        from beat_this.inference import CHECKPOINT_URL, Audio2Frames
        from beat_this.model.postprocessor import Postprocessor

        # Descarga una sola vez; la carga desde archivo local usa el modo seguro (weights_only)
        pesos = carpeta_modelos / f"beat_this-{perfil.modelo_beats}.ckpt"
        if not pesos.exists():
            carpeta_modelos.mkdir(parents=True, exist_ok=True)
            torch.hub.download_url_to_file(
                f"{CHECKPOINT_URL}/{perfil.modelo_beats}.ckpt", str(pesos), progress=False
            )
        self.modelo = Audio2Frames(str(pesos), device=perfil.dispositivo)
        self.picos = Postprocessor(type="minimal", fps=CUADROS_POR_S)
        self.cfg = cfg

    def analizar(self, audio: np.ndarray, frecuencia: int) -> Beats:
        logits_beat, logits_uno = self.modelo(audio, frecuencia)
        tiempos, tiempos_uno = self.picos(logits_beat, logits_uno)
        lb, lu = logits_beat.cpu().numpy(), logits_uno.cpu().numpy()
        cuadros, unos, c_beat, c_uno = decodificar(
            lb, lu, np.asarray(tiempos) * CUADROS_POR_S, np.asarray(tiempos_uno) * CUADROS_POR_S,
            CUADROS_POR_S, self.cfg,
        )
        return Beats(refinar(cuadros / CUADROS_POR_S, lb), unos, c_beat, c_uno, self.cfg["tolerancia_intervalo"])
