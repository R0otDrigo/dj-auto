"""Configuración, rutas y perfil del equipo."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]


def cargar(ruta: Path | None = None) -> dict:
    with open(ruta or RAIZ / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def carpeta_datos() -> Path:
    """Donde se escribe: biblioteca, votos, ajustes y registros. El instalador la separa del programa con DJ_AUTO_DATOS."""
    return Path(os.environ.get("DJ_AUTO_DATOS") or RAIZ)


def carpeta(cfg: dict, nombre: str) -> Path:
    ruta = Path(cfg["rutas"][nombre])
    if ruta.is_absolute():
        return ruta
    propia = carpeta_datos() / ruta
    # Los modelos pueden venir con el programa: solo se leen
    return RAIZ / ruta if nombre == "modelos" and not propia.exists() and (RAIZ / ruta).exists() else propia


def prueba_fase0(cfg: dict) -> tuple[set[str], int]:
    """Identificadores de la prueba y aciertos mínimos. Es una lista fija, no depende de las carpetas."""
    datos = json.loads((RAIZ / cfg["prueba_fase0"]).read_text(encoding="utf-8"))
    return {c["id"] for c in datos["canciones"]}, datos["minimo"]


@dataclass(frozen=True)
class Perfil:
    nombre: str
    modelo_beats: str
    dispositivo: str
    hilos: int


def elegir_perfil(cfg: dict, pedido: str | None = None) -> Perfil:
    """Usa el perfil pedido, el de la configuración o, con 'auto', el que detecte."""
    import torch

    nombre = pedido or cfg["perfil"]
    if nombre == "auto":
        nombre = "basico"
        if torch.cuda.is_available():
            vram = torch.cuda.get_device_properties(0).total_memory / 1024**3
            limites = cfg["deteccion_perfil"]
            if vram >= limites["vram_potente_gb"]:
                nombre = "potente"
            elif vram >= limites["vram_medio_gb"]:
                nombre = "medio"
    if nombre not in cfg["perfiles"]:
        raise ValueError(f"Perfil desconocido: {nombre}")
    datos = dict(cfg["perfiles"][nombre])
    if datos["dispositivo"] == "cuda" and not torch.cuda.is_available():
        datos["dispositivo"] = "cpu"  # CUDA nunca es obligatorio
    return Perfil(nombre=nombre, **datos)


def limitar_equipo(perfil: Perfil) -> None:
    """Limita hilos y núcleos para aproximar un equipo más modesto."""
    if perfil.hilos <= 0:
        return
    import psutil
    import torch

    torch.set_num_threads(perfil.hilos)
    proceso = psutil.Process()
    proceso.cpu_affinity(proceso.cpu_affinity()[: perfil.hilos])
