"""Lo que el usuario elige en la ventana. Vive en la carpeta de datos, aparte de config.yaml."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dj_auto.config import carpeta_datos

INICIAL = {
    "fuentes": [],        # música fuera de `musica/`: [{"ruta": carpeta o archivo, "genero": "" para usar el nombre de la carpeta}]
    "perfil": "auto",
    "salida": None,       # nombre del aparato de sonido; vacío es el de Windows
    "volumen": 80,        # de 0 a 100
    "ritmo": "normal",
    "texto": 1.0,         # tamaño de la letra
}


def archivo() -> Path:
    return carpeta_datos() / "ajustes.json"


def registros() -> Path:
    d = carpeta_datos() / "registros"
    d.mkdir(parents=True, exist_ok=True)
    return d


def leer() -> dict:
    """Un archivo roto o viejo no impide abrir el programa: lo que falte queda en su valor inicial."""
    try:
        datos = json.loads(archivo().read_text("utf-8"))
        return INICIAL | {k: v for k, v in datos.items() if k in INICIAL}
    except (OSError, ValueError, AttributeError):
        return dict(INICIAL)


def guardar(**cambios) -> dict:
    datos = leer() | cambios
    archivo().parent.mkdir(parents=True, exist_ok=True)
    temporal = archivo().with_suffix(f".{os.getpid()}.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), "utf-8")
    temporal.replace(archivo())   # de una vez: un corte de luz no lo deja a medias
    return datos


def agregar_fuentes(rutas: list, genero: str = "") -> list[dict]:
    """Recuerda carpetas o canciones nuevas. La última elegida va primero; elegir otra vez cambia su género."""
    nuevas = [{"ruta": str(Path(r).resolve()), "genero": genero.strip()} for r in rutas]
    claves = {f["ruta"].lower() for f in nuevas}
    return guardar(fuentes=nuevas + [f for f in leer()["fuentes"] if f["ruta"].lower() not in claves])["fuentes"]


def visibles(fichas: list[dict]) -> list[dict]:
    """Sin las canciones de carpetas que la persona pidió olvidar. Su análisis se conserva por si vuelve a agregarlas."""
    fuentes = [Path(f["ruta"]) for f in leer()["fuentes"]]
    dentro = lambda p: not p.is_absolute() or any(p == f or p.is_relative_to(f) for f in fuentes)
    return [f for f in fichas if dentro(Path(f["ruta"]))]


def aplicar(cfg: dict) -> dict:
    """Pone los ajustes sobre la configuración ya leída."""
    a = leer()
    if a["perfil"] in ("auto", *cfg["perfiles"]):
        cfg["perfil"] = a["perfil"]
    if a["ritmo"] in cfg["dj"]["ritmos"]:
        cfg["dj"]["ritmo"] = a["ritmo"]
    if a["salida"]:
        cfg["dj"]["vivo"] = (cfg["dj"].get("vivo") or {}) | {"salida": a["salida"]}
    return a
