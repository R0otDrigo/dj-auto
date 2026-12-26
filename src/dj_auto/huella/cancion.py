"""Una canción lista para mezclar: ficha, capas y huella, con lo pesado guardado en disco."""

from __future__ import annotations

import hashlib
import json
import os
import pickle
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np

from dj_auto import audio as au
from dj_auto.analisis import capas as modulo_capas
from dj_auto.analisis import correccion
from dj_auto.config import carpeta
from dj_auto.ficha import MARCA
from dj_auto.huella import anclas, ganchos, palabras
from dj_auto.huella.calcular import VERSION, calcular


class ErrorCancion(ValueError):
    """La canción no se puede usar para mezclar."""


@dataclass(eq=False)   # dos cuentas de una misma canción no se comparan número por número
class Cancion:
    id: str
    nombre: str
    genero: str
    confiable: bool     # permite mezclas largas
    huella: dict
    carpeta: Path

    @cached_property
    def capas(self) -> np.ndarray:
        return modulo_capas.leer(self.carpeta / "capas")

    def soltar(self) -> None:
        self.__dict__.pop("capas", None)


def _leer_huella(archivo: Path) -> dict | None:
    try:
        return pickle.loads(archivo.read_bytes()) if archivo.exists() else None   # archivo propio, escrito aquí mismo
    except (pickle.UnpicklingError, EOFError, AttributeError, ImportError, IndexError, ValueError):
        return None   # quedó a medias: se rehace


def _medir(cancion: Cancion, t: np.ndarray, u: np.ndarray, cfg: dict, archivo: Path) -> dict:
    marca = archivo.parent / MARCA
    try:
        h = calcular(cancion.capas, t, u, cfg)
    except (MemoryError, OSError):   # culpa de la PC, no de la canción: otra vez será
        raise
    except Exception as e:
        marca.write_text(f"{type(e).__name__}: {e}", "utf-8")
        raise ErrorCancion(f"no se pudo medir su ritmo ({type(e).__name__}: {e})") from e
    temporal = archivo.with_name(f"{archivo.name}.{os.getpid()}.tmp")
    temporal.write_bytes(pickle.dumps(h))
    os.replace(temporal, archivo)
    marca.unlink(missing_ok=True)
    return h


def preparar(cfg: dict, ficha: dict, perfil, separador=None, ajuste: list[dict] | None = None):
    """Devuelve (canción, separador). El ajuste permite contar a la mitad o al doble."""
    from dj_auto.ficha import genero

    base = carpeta(cfg, "biblioteca") / ficha["id"]
    if not modulo_capas.existen(base / "capas"):
        separador = separador or modulo_capas.Separador(carpeta(cfg, "modelos"), perfil.dispositivo, cfg["capas"])
        x = au.leer(carpeta(cfg, "musica") / ficha["ruta"], modulo_capas.FS)
        modulo_capas.guardar(base / "capas", separador.separar(x))
    t, u = correccion.aplicar(ficha["tiempos"], ficha["unos"], ficha["correcciones"] + (ajuste or []),
                              cfg["beats"]["tiempos_por_compas"], ficha["duracion"])
    marca = hashlib.sha256(json.dumps([VERSION, cfg["huella"], t.tolist(), u.tolist()]).encode()).hexdigest()[:10]
    archivo = base / f"huella-{marca}.pkl"
    cancion = Cancion(ficha["id"], Path(ficha["ruta"]).stem, genero(ficha),
                      ficha["veredicto"] == "bien" or bool(ficha["correcciones"])
                      or min(ficha["confianza_beat"], ficha["confianza_uno"]) >= cfg["beats"]["confianza_minima"],
                      {}, base)
    cancion.huella = _leer_huella(archivo) or _medir(cancion, t, u, cfg, archivo)
    cancion.huella |= ganchos.encontrar(cancion.huella)  # se rehace siempre: es inmediato y la caché puede ser anterior
    estructura = base / "estructura.json"
    if estructura.exists():
        cancion.huella |= ganchos.con_estructura(cancion.huella, json.loads(estructura.read_text("utf-8")))
    letra = base / "palabras.json"
    if letra.exists():
        cancion.huella |= palabras.colocar(cancion.huella, json.loads(letra.read_text("utf-8")), cfg["palabras"]["prob_minima"])
    anclas.fuerza(cancion.huella)    # ya con las secciones del modelo de estructura; cuesta unos 12 ms
    return cancion, separador
