"""Coros, estrofas e instrumentales con SongFormer. Corre en otro entorno y con vigilante de memoria."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from dj_auto.config import carpeta

RAIZ = Path(__file__).resolve().parents[3]


def completar(cfg: dict, fichas: list[dict], avisar=print) -> int:
    """Analiza las canciones que falten. Sin el modelo instalado, el programa sigue con su propia estimación."""
    sitio = carpeta(cfg, "modelos") / "songformer"
    python, repo = sitio / ".venv" / "Scripts" / "python.exe", sitio / "repo"
    base = carpeta(cfg, "biblioteca")
    # Una canción importada puede no tener aquí su archivo original
    faltan = [f for f in fichas if not (base / f["id"] / "estructura.json").exists() and (carpeta(cfg, "musica") / f["ruta"]).is_file()]
    if not faltan:
        return 0
    if not (python.exists() and (repo / "model.safetensors").exists()):
        avisar("Sin SongFormer: los momentos hit quedan estimados")
        return 0
    trabajos = []
    for f in sorted(faltan, key=lambda f: f["duracion"]):  # las largas al final: son las que más memoria piden
        (base / f["id"]).mkdir(parents=True, exist_ok=True)
        trabajos.append({"audio": str(carpeta(cfg, "musica") / f["ruta"]), "salida": str(base / f["id"] / "estructura.json")})
    with tempfile.TemporaryDirectory() as d:
        lista = Path(d) / "trabajos.json"
        lista.write_text(json.dumps(trabajos), "utf-8")
        subprocess.run([sys.executable, "-X", "utf8", str(RAIZ / "herramientas" / "vigilar.py"), str(python), "-I", "-X", "utf8",
                        str(RAIZ / "herramientas" / "songformer" / "correr.py"), str(repo), str(lista)], check=False)
    hechas = sum(Path(t["salida"]).exists() for t in trabajos)
    if hechas < len(trabajos):
        avisar(f"SongFormer no pudo con {len(trabajos) - hechas} canciones: sus momentos hit quedan estimados y se intentará otra vez en el próximo análisis")
    return hechas
