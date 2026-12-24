"""Una canción lista para mezclar: ficha, capas y huella, con lo pesado guardado en disco."""

from __future__ import annotations

import hashlib
import json
import pickle
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np

from dj_auto import audio as au
from dj_auto.analisis import capas as modulo_capas
from dj_auto.analisis import correccion
from dj_auto.config import carpeta
from dj_auto.huella import ganchos
from dj_auto.huella.calcular import VERSION, calcular


@dataclass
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
    if archivo.exists():
        cancion.huella = pickle.loads(archivo.read_bytes())  # archivo propio, escrito aquí mismo
    else:
        cancion.huella = calcular(cancion.capas, t, u, cfg)
        archivo.write_bytes(pickle.dumps(cancion.huella))
    cancion.huella |= ganchos.encontrar(cancion.huella)  # se rehace siempre: es inmediato y la caché puede ser anterior
    estructura = base / "estructura.json"
    if estructura.exists():
        cancion.huella |= ganchos.con_estructura(cancion.huella, json.loads(estructura.read_text("utf-8")))
    return cancion, separador
