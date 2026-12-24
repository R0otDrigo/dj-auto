"""Comandos: analizar, revisar, mezclar, dj, vivo, escuchar, resultados y estado"""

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
    m = sub.add_parser("mezclar", help="dos canciones: 5 transiciones con reporte")
    m.add_argument("a", help="parte del nombre de la canción que sale")
    m.add_argument("b", help="parte del nombre de la canción que entra")
    m.add_argument("--semilla", type=int, default=1)
    m.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    d = sub.add_parser("dj", help="una sesión que se mezcla sola a partir de un género o una canción")
    d.add_argument("inicio", help="género o parte del nombre de una canción")
    d.add_argument("--minutos", type=float, default=10)
    d.add_argument("--pedido", action="append", default=[], metavar="M:SS=TEXTO", help="a ese minuto alguien pide un género o canción")
    d.add_argument("--ritmo", choices=["tranquilo", "normal", "rapido"], help="cuánto suena cada canción")
    d.add_argument("--semilla", type=int, default=1)
    d.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    v = sub.add_parser("vivo", help="toca por los parlantes y recibe pedidos por la consola mientras suena")
    v.add_argument("inicio", help="género o parte del nombre de una canción")
    v.add_argument("--ritmo", choices=["tranquilo", "normal", "rapido"], help="cuánto suena cada canción")
    v.add_argument("--semilla", type=int, default=1)
    v.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    e = sub.add_parser("escuchar", help="página para opinar de las mezclas y hacer la prueba a ciegas")
    e.add_argument("--puerto", type=int, default=8766)
    e.add_argument("--sin-abrir", action="store_true")
    sub.add_parser("resultados", help="resultado de la prueba a ciegas")
    sub.add_parser("aprendido", help="qué ha aprendido de tus votos")
    sub.add_parser("estado", help="cuenta canciones y veredictos")
    args = p.parse_args()
    cfg = config.cargar()
    if getattr(args, "ritmo", None):
        cfg["dj"]["ritmo"] = args.ritmo

    if args.orden == "analizar":
        from dj_auto.proceso import analizar

        errores = analizar(cfg, args.max, args.perfil, args.repetir)["errores"]
        from dj_auto.analisis.estructura import completar
        from dj_auto.config import carpeta
        from dj_auto.ficha import Biblioteca

        completar(cfg, Biblioteca(carpeta(cfg, "biblioteca")).todas())
        if errores:
            sys.exit(1)
    elif args.orden == "revisar":
        from dj_auto.revision import servir

        servir(cfg, args.puerto, not args.sin_abrir)
    elif args.orden == "mezclar":
        from dj_auto.motor.sesion import probar

        try:
            probar(cfg, args.a, args.b, args.perfil, args.semilla)
        except ValueError as e:
            sys.exit(str(e))
    elif args.orden == "dj":
        from dj_auto.motor.dj import Pedido, crear

        try:
            pedidos = []
            for x in args.pedido:
                hora, _, texto = x.partition("=")
                m, _, s = hora.partition(":")
                pedidos.append(Pedido(int(m) * 60 + int(s), texto))
            crear(cfg, args.inicio, args.minutos, pedidos, args.perfil, args.semilla)
        except ValueError as e:
            sys.exit(str(e))
    elif args.orden == "aprendido":
        from dj_auto.motor.aprender import resumen

        print(resumen(cfg))
    elif args.orden == "vivo":
        from dj_auto.motor.vivo import iniciar

        try:
            iniciar(cfg, args.inicio, args.perfil, args.semilla)
        except ValueError as e:
            sys.exit(str(e))
    elif args.orden == "escuchar":
        from dj_auto import servidor
        from dj_auto.app.evaluar import crear_servidor

        servidor.servir(crear_servidor(cfg, args.puerto), not args.sin_abrir)
    elif args.orden == "resultados":
        from dj_auto.app.evaluar import resultados

        print(resultados(cfg))
    else:
        from dj_auto.ficha import Biblioteca

        de_prueba, minimo = config.prueba_fase0(cfg)
        todas = Biblioteca(config.carpeta(cfg, "biblioteca")).todas()
        fichas = [f for f in todas if f["id"] in de_prueba]
        cuenta = {v: sum(f["veredicto"] == v for f in fichas) for v in ("bien", "mal", None)}
        print(f"{len(todas)} analizadas. Prueba de {len(fichas)} (mínimo {minimo} bien): {cuenta['bien']} bien, {cuenta['mal']} mal, {cuenta[None]} sin revisar")


if __name__ == "__main__":
    main()
