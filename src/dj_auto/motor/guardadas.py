"""Mezclas que la persona guardó: se repiten iguales y esas dos canciones van juntas más seguido.

Se guarda el sonido del puente y no la receta. Así suena exactamente igual aunque cambien los votos o el programa.
Quedan en `evaluacion/guardadas/`: el audio y una lista a la que solo se agregan líneas.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto import diario, tecnicas
from dj_auto.config import carpeta

FS = 44100
_cache: dict[str, tuple] = {}


def donde(cfg: dict) -> Path:
    return carpeta(cfg, "evaluacion") / "guardadas"


@dataclass
class _Guardada:
    """Se comporta como una candidata ya elegida."""

    tecnica: object
    i: int
    j: int
    largo: int
    factores: dict
    medidas: dict
    puntaje: float
    tipo: str
    motivo: str = "La guardaste: suena igual que esa vez."
    orden: float = 0.0
    previo: float = 0.0


def leer(cfg: dict) -> list[dict]:
    """Las que siguen guardadas, de la más vieja a la más nueva."""
    lista = donde(cfg) / "lista.jsonl"
    if not lista.exists():
        return []
    marca = lista.stat().st_mtime_ns, lista.stat().st_size
    if _cache.get(str(lista), (None,))[0] != marca:
        hay: dict[str, dict] = {}
        for x in diario.leer(lista):
            if x.get("quitada"):
                hay.pop(x["clave"], None)
            elif (lista.parent / x["archivo"]).exists():
                hay[x["clave"]] = x
        _cache[str(lista)] = marca, list(hay.values())
    return _cache[str(lista)][1]


def juntas(cfg: dict) -> set[tuple[str, str]]:
    return {tuple(x["ids"]) for x in leer(cfg)}


def _simple(x):
    if isinstance(x, dict):
        return {k: _simple(v) for k, v in x.items() if not isinstance(v, np.ndarray)}
    if isinstance(x, (list, tuple, set)):
        return [_simple(v) for v in x]
    return x.item() if isinstance(x, np.generic) else x


def clave(a, paso) -> str:
    return f"{a.id[:12]}-{paso.b.id[:12]}-{paso.origen}-{len(paso.audio)}"


def escribir(cfg: dict, a, paso, g: float, destino: Path) -> dict:
    """Deja en `destino` el audio del cambio y sus datos. `g`: el volumen de la sesión, que se quita para guardarlo como el original."""
    c, b, nombre = paso.candidata, paso.b, clave(a, paso)
    destino.mkdir(parents=True, exist_ok=True)
    x = paso.audio / np.float32(g)
    escala = max(1.0, float(np.abs(x).max()) / 0.99)      # el puente puede pasar de 1: el tope se pone al tocarlo
    tiempo = lambda s, k: float(s.huella["tiempos"][s.huella["frag"][k]])
    dato = {"clave": nombre, "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"), "archivo": f"{nombre}.flac", "ids": [a.id, b.id], "a": a.nombre, "b": b.nombre,
            "generos": [getattr(a, "genero", ""), getattr(b, "genero", "")], "escala": escala, "origen": int(paso.origen), "union": int(paso.union), "sigue": int(paso.sigue),
            "tecnica": c.tecnica.nombre, "beats": int(c.largo), "sale_s": tiempo(a, c.i), "entra_s": tiempo(b, c.j), "tipo": getattr(c, "tipo", "hit"),
            "puntaje": float(c.puntaje), "factores": _simple(c.factores), "medidas": _simple(c.medidas)}
    parte = destino / (dato["archivo"] + ".parte")        # con la PC apagada a medias no queda un audio roto
    sf.write(parte, x / np.float32(escala), FS, format="FLAC", subtype="PCM_24")
    parte.replace(destino / dato["archivo"])
    (destino / f"{nombre}.json").write_text(json.dumps(dato, ensure_ascii=False), "utf-8")
    return dato


def guardar(cfg: dict, a, paso, g: float) -> dict:
    """`paso`: la transición como sonó, con su audio al volumen `g` de la sesión."""
    ya = next((x for x in leer(cfg) if x["clave"] == clave(a, paso)), None)
    if not ya:
        ya = escribir(cfg, a, paso, g, donde(cfg))
        diario.anotar(donde(cfg) / "lista.jsonl", ya)
    return ya


def copiar(cfg: dict, de: Path, nombre: str) -> dict:
    """Guarda una que ya estaba escrita en otra carpeta: así llegan las de la página de escucha."""
    ya = next((x for x in leer(cfg) if x["clave"] == nombre), None)
    if ya:
        return ya
    dato = json.loads((de / f"{nombre}.json").read_text("utf-8")) | {"fecha": time.strftime("%Y-%m-%dT%H:%M:%S")}
    donde(cfg).mkdir(parents=True, exist_ok=True)
    for fin in ("json", "flac"):
        shutil.copyfile(de / f"{nombre}.{fin}", donde(cfg) / f"{nombre}.{fin}")
    diario.anotar(donde(cfg) / "lista.jsonl", dato)
    return dato


def quitar(cfg: dict, nombre: str) -> bool:
    """La olvida y borra su audio."""
    x = next((x for x in leer(cfg) if x["clave"] == nombre), None)
    if not x:
        return False
    diario.anotar(donde(cfg) / "lista.jsonl", {"clave": nombre, "quitada": True})
    for fin in ("json", "flac"):
        (donde(cfg) / f"{nombre}.{fin}").unlink(missing_ok=True)
    return True


def armar(cfg: dict, x: dict, a, b, g: float):
    """La transición guardada, lista para sonar al volumen `g`."""
    from dj_auto.motor.dj import Paso

    audio, fs = sf.read(donde(cfg) / x["archivo"], dtype="float32", always_2d=True)
    if fs != FS or x["union"] > len(audio) or x["sigue"] >= round(float(b.huella["duracion"]) * FS):
        raise ValueError("no corresponde a estas canciones")
    cerca = lambda s, t: int(np.abs(np.asarray(s.huella["tiempos"])[s.huella["frag"]] - t).argmin())
    tecnica = next((t for t in tecnicas.todas() if t.nombre == x["tecnica"]), None) or _Retirada(x["tecnica"])
    c = _Guardada(tecnica, cerca(a, x["sale_s"]), cerca(b, x["entra_s"]), x["beats"], dict(x["factores"]), dict(x["medidas"]) | {"guardada": x["clave"]}, x["puntaje"], x["tipo"])
    return Paso(b, c, audio * np.float32(x["escala"] * g), x["origen"], x["union"], x["sigue"], 0.0)


@dataclass
class _Retirada:
    """Una técnica que el programa ya no usa. La mezcla guardada sigue valiendo."""

    nombre: str
    descripcion: str = "Mezcla guardada"
    mezcla_larga: bool = False
