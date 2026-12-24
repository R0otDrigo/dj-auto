"""Técnicas disponibles. Para agregar una, crea su módulo aquí: el motor la encuentra solo."""

from __future__ import annotations

import importlib
import pkgutil

from dj_auto.tecnicas.base import Tecnica


def todas() -> list[Tecnica]:
    for m in pkgutil.iter_modules(__path__):
        if m.name not in ("base", "piezas"):
            importlib.import_module(f"{__name__}.{m.name}")
    return sorted((c() for c in Tecnica.__subclasses__()), key=lambda t: t.nombre)
