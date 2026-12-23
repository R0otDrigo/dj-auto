"""Comandos: dj-auto analizar | revisar | estado"""

from __future__ import annotations

import argparse
import sys

from dj_auto import config


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="dj-auto")
    sub = p.add_subparsers(dest="orden", required=True)
    a = sub.add_parser("analizar", help="analiza las canciones nuevas de musica/")
    a.add_argument("--max", type=int, help="solo las primeras N canciones")
    a.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    a.add_argument("--repetir", action="store_true", help="vuelve a analizar todo")
    r = sub.add_parser("revisar", help="abre la página para escuchar y corregir")
    r.add_argument("--puerto", type=int, default=8765)
    r.add_argument("--sin-abrir", action="store_true")
    sub.add_parser("estado", help="cuenta canciones y veredictos")
    args = p.parse_args()
    cfg = config.cargar()

    if args.orden == "analizar":
        from dj_auto.proceso import analizar

        if analizar(cfg, args.max, args.perfil, args.repetir)["errores"]:
            sys.exit(1)
    elif args.orden == "revisar":
        from dj_auto.revision import servir

        servir(cfg, args.puerto, not args.sin_abrir)
    else:
        from dj_auto.ficha import Biblioteca, genero

        prueba = cfg["prueba_fase0"]
        todas = Biblioteca(config.carpeta(cfg, "biblioteca")).todas()
        fichas = [f for f in todas if genero(f) in prueba["carpetas"]]
        cuenta = {v: sum(f["veredicto"] == v for f in fichas) for v in ("bien", "mal", None)}
        print(f"{len(todas)} analizadas. Prueba de {len(fichas)} (mínimo {prueba['aciertos_minimos']} bien): {cuenta['bien']} bien, {cuenta['mal']} mal, {cuenta[None]} sin revisar")


if __name__ == "__main__":
    main()
