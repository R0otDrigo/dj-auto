"""Lectura de audio con FFmpeg. La carpeta de música solo se lee."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import warnings
from functools import lru_cache
from pathlib import Path

import numpy as np


class ErrorAudio(Exception):
    """El archivo no se puede usar; el mensaje explica por qué."""


@lru_cache
def buscar_ffmpeg() -> str:
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"   # un ffmpeg.exe suelto en la carpeta actual no cuenta
    encontrado = shutil.which("ffmpeg")
    if encontrado:
        return encontrado
    # Un programa abierto antes de instalar FFmpeg no ve el PATH nuevo
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    for ruta in sorted(base.glob("Gyan.FFmpeg*/**/bin/ffmpeg.exe")):
        return str(ruta)
    raise ErrorAudio("No encuentro FFmpeg. Instálalo con: winget install Gyan.FFmpeg.Shared")


def leer(ruta: Path, frecuencia: int = 44100, duracion_minima_s: float = 0) -> np.ndarray:
    """Devuelve audio estéreo float32 con forma (muestras, 2)."""
    orden = [
        buscar_ffmpeg(), "-v", "error", "-nostdin", "-i", str(ruta),
        "-map", "0:a:0", "-ac", "2", "-ar", str(frecuencia), "-f", "f32le", "-",
    ]
    r = subprocess.run(orden, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not r.stdout:
        detalle = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ErrorAudio(f"no se puede leer ({detalle[-1] if detalle else 'sin audio'})")
    if r.stderr.strip():
        warnings.warn(f"{ruta.name}: FFmpeg avisó de posibles daños; revisa que esté completa", stacklevel=2)
    audio = np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, 2)
    duracion = len(audio) / frecuencia
    if duracion < duracion_minima_s:
        raise ErrorAudio(f"dura {duracion:.1f} s y el mínimo es {duracion_minima_s} s")
    if not np.isfinite(audio).all():
        raise ErrorAudio("contiene muestras inválidas")
    if np.abs(audio).max() < 1e-4:
        raise ErrorAudio("está en silencio")
    return audio


def huella_archivo(ruta: Path) -> str:
    """Identificador por contenido: sirve aunque el archivo cambie de nombre."""
    with open(ruta, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()[:16]


def listar(carpeta: Path, extensiones: list[str]) -> list[Path]:
    permitidas = {e.lower() for e in extensiones}
    return sorted(
        (p for p in carpeta.rglob("*") if p.is_file() and p.suffix.lower() in permitidas),
        key=lambda p: str(p).lower(),
    )
