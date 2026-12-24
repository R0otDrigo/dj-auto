"""Palabras con su tiempo, con Whisper local. Corre aparte y con vigilante. La letra se queda en la biblioteca de esta PC."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from dj_auto.config import carpeta

RAIZ = Path(__file__).resolve().parents[3]
PESOS = {"large-v3-turbo": "large-v3-turbo.pt", "small": "small.pt"}


def completar(cfg: dict, fichas: list[dict], avisar=print) -> int:
    """Escucha las voces que falten. Sin Whisper instalado, solo se pierde la técnica "misma palabra"."""
    sitio, guion, modelo = carpeta(cfg, "modelos") / "whisper", RAIZ / "herramientas" / "whisper" / "correr.py", cfg["palabras"]["modelo"]
    base = carpeta(cfg, "biblioteca")
    trabajos = [{"voz": str(base / f["id"] / "capas" / "voz.flac"), "salida": str(base / f["id"] / "palabras.json")} for f in fichas
                if (base / f["id"] / "capas" / "voz.flac").exists() and not (base / f["id"] / "palabras.json").exists()]
    if not trabajos or not (guion.exists() and (sitio / "libs").is_dir() and (sitio / "pesos" / PESOS[modelo]).is_file()):
        return 0
    avisar(f"Buscando palabras en {len(trabajos)} canciones")
    with tempfile.TemporaryDirectory() as d:
        lista = Path(d) / "trabajos.json"
        lista.write_text(json.dumps(trabajos), "utf-8")
        subprocess.run([sys.executable, "-X", "utf8", str(RAIZ / "herramientas" / "vigilar.py"), sys.executable, "-X", "utf8",
                        str(guion), str(sitio), modelo, str(lista)], check=False)
    return sum(Path(t["salida"]).exists() for t in trabajos)
