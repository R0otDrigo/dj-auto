"""Prepara la música nueva igual que "Agregar música": ritmo, instrumentos separados y medidas."""

import argparse

from dj_auto import ajustes, config
from dj_auto.proceso import analizar, reunir

p = argparse.ArgumentParser(prog="dj-auto analizar")
p.add_argument("--perfil", default="medio", choices=["auto", "potente", "medio", "basico"], help="medio usa todos los núcleos; basico, 4")
p.add_argument("--repetir", action="store_true", help="vuelve a analizar todo")
a = p.parse_args()
cfg = config.cargar()
r = analizar(cfg, perfil_pedido=a.perfil, repetir=a.repetir, archivos=reunir(cfg, ajustes.leer()["fuentes"]), completa=True)
raise SystemExit(1 if r["errores"] else 0)
