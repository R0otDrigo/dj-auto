"""Archivos con un dato JSON por línea: votos y medidas. Un corte de luz puede dejar una línea a medias; las demás se siguen leyendo."""

from __future__ import annotations

import json
import os
from pathlib import Path


def leer(p: Path) -> list[dict]:
    """Salta lo ilegible sin borrarlo: el archivo del usuario no se toca al leer."""
    salida = []
    for linea in p.read_text("utf-8", errors="replace").split("\n") if p.exists() else []:
        try:
            x = json.loads(linea) if linea.strip() else None
        except ValueError:
            continue
        if isinstance(x, dict):
            salida.append(x)
    return salida


def anotar(p: Path, *datos: dict) -> None:
    """Agrega y no vuelve hasta que esté en el disco. Si la última línea quedó a medias, empieza en una nueva."""
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("ab+") as f:
        if f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in datos).encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
