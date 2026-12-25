"""Separa voz, batería, bajo y melodía con Demucs y guarda las capas en FLAC."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

CAPAS = ("bateria", "bajo", "melodia", "voz")
_ORIGEN = {"bateria": "drums", "bajo": "bass", "melodia": "other", "voz": "vocals"}
FS = 44100


class Separador:
    def __init__(self, carpeta_modelos: Path, dispositivo: str, cfg: dict):
        os.environ["HF_HOME"] = str(carpeta_modelos / "hf")
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
        os.environ["HF_HUB_OFFLINE"] = "1"   # lo que falte se baja aquí, comprobado; después no se consulta internet
        if cfg["modelo"] == "htdemucs":
            from dj_auto.modelos import asegurar_demucs

            asegurar_demucs(carpeta_modelos)
        from demucs.pretrained import get_model

        self.modelo, self.dispositivo, self.cfg = get_model(cfg["modelo"]), dispositivo, cfg

    def separar(self, audio: np.ndarray) -> np.ndarray:
        """Audio (muestras, 2) a capas (4, muestras, 2) cuya suma es exactamente el original."""
        import torch
        from demucs.apply import apply_model

        x = torch.from_numpy(audio.T.copy())
        media, escala = x.mean(), x.mean(0).std() + 1e-8
        with torch.inference_mode():
            y = apply_model(self.modelo, ((x - media) / escala)[None], device=self.dispositivo,
                            shifts=0, overlap=self.cfg["solape"])[0]
        y = (y * escala + media).cpu().numpy()
        capas = np.stack([y[self.modelo.sources.index(_ORIGEN[c])].T for c in CAPAS])
        # Lo que Demucs no asignó a nadie va con la melodía: así no cambia el sonido al unir
        capas[CAPAS.index("melodia")] += audio - capas.sum(0)
        return capas


def existen(carpeta: Path) -> bool:
    return all((carpeta / f"{c}.flac").exists() for c in CAPAS)


def guardar(carpeta: Path, capas: np.ndarray) -> None:
    """Escribe con nombre temporal para que un corte no deje capas a medias. Comprimir es lento: las cuatro a la vez."""
    carpeta.mkdir(parents=True, exist_ok=True)

    def una(nombre: str, x: np.ndarray) -> None:
        # Una capa sola puede pasar de 1 aunque la mezcla no lo haga: se guarda a la mitad
        temporal = carpeta / f"{nombre}.tmp.flac"
        sf.write(temporal, np.clip(x * 0.5, -1, 1), FS, subtype="PCM_24")
        temporal.replace(carpeta / f"{nombre}.flac")

    with ThreadPoolExecutor(len(CAPAS)) as hilos:
        list(hilos.map(una, CAPAS, capas))


def leer(carpeta: Path) -> np.ndarray:
    """Las cuatro a la vez y directo a su lugar: sin copias intermedias, que en una canción son cientos de MB."""
    info = [sf.info(carpeta / f"{c}.flac") for c in CAPAS]
    if len({(x.frames, x.channels) for x in info}) != 1:
        raise OSError(f"las capas de {carpeta.parent.name} no miden lo mismo")
    r = np.empty((len(CAPAS), info[0].frames, info[0].channels), np.float32)

    def una(k: int) -> None:
        with sf.SoundFile(carpeta / f"{CAPAS[k]}.flac") as f:
            if len(f.read(out=r[k])) != info[k].frames:
                raise OSError(f"{CAPAS[k]}.flac está incompleto en {carpeta.parent.name}")
        r[k] *= 2

    with ThreadPoolExecutor(len(CAPAS)) as hilos:
        list(hilos.map(una, range(len(CAPAS))))
    return r
