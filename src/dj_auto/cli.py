"""Comandos: app, analizar, revisar, mezclar, dj, base, vivo, escuchar, resultados, aprendido, estado, exportar e importar"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dj_auto import config


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="dj-auto")
    sub = p.add_subparsers(dest="orden", required=True)
    a = sub.add_parser("analizar", help="analiza las canciones nuevas de musica/")
    a.add_argument("--max", type=int, help="solo las primeras N canciones")
    a.add_argument("--genero", help="solo las de este género")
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
    t = sub.add_parser("entrenar", help="arma uniones nuevas de parejas distintas para votarlas rápido")
    t.add_argument("--cuantas", type=int, default=5)
    t.add_argument("--tecnica", action="append", help="solo esta técnica; se puede repetir")
    t.add_argument("--pareja", action="append", nargs=2, default=[], metavar=("A", "B"), help="une estas dos canciones; se puede repetir")
    t.add_argument("--semilla", type=int)
    t.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    d = sub.add_parser("dj", help="una sesión que se mezcla sola a partir de un género o una canción")
    d.add_argument("inicio", help="género o parte del nombre de una canción")
    d.add_argument("--minutos", type=float, default=10)
    d.add_argument("--pedido", action="append", default=[], metavar="M:SS=TEXTO", help="a ese minuto alguien pide un género o canción")
    d.add_argument("--ritmo", choices=["tranquilo", "normal", "rapido"], help="cuánto suena cada canción")
    d.add_argument("--semilla", type=int, default=1)
    d.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    b = sub.add_parser("base", help="un edit para exportar: varias canciones cantan sobre un solo ritmo")
    b.add_argument("sobre", metavar="ritmo", help="dembow, cumbia, salsa, merengue, electronica o parte del nombre de una canción")
    b.add_argument("canciones", nargs="+", help="de 2 a 6 canciones, por parte del nombre")
    b.add_argument("--compases", type=int, help="lo más que suena cada canción, de 4 a 32")
    b.add_argument("--semilla", type=int, default=1)
    b.add_argument("--salida", help="archivo .wav, .mp3 o .m4a")
    b.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    v = sub.add_parser("vivo", help="toca por los parlantes y recibe pedidos por la consola mientras suena")
    v.add_argument("inicio", help="género o parte del nombre de una canción")
    v.add_argument("--ritmo", choices=["tranquilo", "normal", "rapido"], help="cuánto suena cada canción")
    v.add_argument("--semilla", type=int, default=1)
    v.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    w = sub.add_parser("app", help="abre la ventana del programa")
    w.add_argument("--muda", action="store_true", help="sin sonido, para ensayar")
    x = sub.add_parser("servicio", help="interno: el motor que usa la ventana")
    x.add_argument("--muda", action="store_true")
    x.add_argument("--padre", type=int)
    e = sub.add_parser("escuchar", help="página para opinar de las mezclas y hacer la prueba a ciegas")
    e.add_argument("--puerto", type=int, default=8766)
    e.add_argument("--sin-abrir", action="store_true")
    sub.add_parser("resultados", help="resultado de la prueba a ciegas")
    sub.add_parser("aprendido", help="qué ha aprendido de tus votos y de los DJs")
    a = sub.add_parser("aprender", help="escucha mezclas hechas por DJs y aprende de sus cambios")
    a.add_argument("archivos", nargs="*", help="mezclas de 1 a 3 horas; sin nada, las nuevas de mezclas_dj/")
    a.add_argument("--perfil", choices=["auto", "potente", "medio", "basico"])
    sub.add_parser("estado", help="cuenta canciones y veredictos")
    z = sub.add_parser("exportar", help="guarda las canciones analizadas en un archivo para otra PC")
    z.add_argument("archivo", help="nombre del .djauto")
    z.add_argument("--genero", help="solo ese género")
    z.add_argument("--capas", choices=["24", "16", "no"], default="24", help="copia exacta, 16 bits (pesa menos de la mitad) o solo el análisis")
    i = sub.add_parser("importar", help="añade las canciones de un .djauto hecho en otra PC")
    i.add_argument("archivo")
    args = p.parse_args()
    if args.orden == "app":
        from dj_auto.app.ventana import abrir

        sys.exit(abrir(args.muda))
    if args.orden == "servicio":
        from dj_auto.motor.servicio import correr

        return correr(args.muda, args.padre)
    cfg = config.cargar()
    from dj_auto.motor.aprender import empezar_con_base

    empezar_con_base(cfg)
    if getattr(args, "ritmo", None):
        cfg["dj"]["ritmo"] = args.ritmo

    if args.orden == "analizar":
        from dj_auto.ajustes import leer
        from dj_auto.ficha import plano
        from dj_auto.proceso import analizar, genero_de, reunir

        archivos = [x for x in reunir(cfg, leer()["fuentes"]) if not args.genero or plano(genero_de(x)) == plano(args.genero)]
        errores = analizar(cfg, args.max, args.perfil, args.repetir, archivos=archivos)["errores"]
        from dj_auto.analisis import estructura, palabras
        from dj_auto.config import carpeta
        from dj_auto.ficha import Biblioteca

        fichas = Biblioteca(carpeta(cfg, "biblioteca")).todas()
        estructura.completar(cfg, fichas)
        palabras.completar(cfg, fichas)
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
    elif args.orden == "entrenar":
        from dj_auto import tecnicas
        from dj_auto.motor import entrenar

        nombres = {t.nombre for t in tecnicas.todas()}
        if mal := set(args.tecnica or ()) - nombres:
            sys.exit(f"No existe la técnica {', '.join(mal)}. Hay: {', '.join(sorted(nombres))}")
        try:
            entrenar.crear(cfg, max(1, args.cuantas), args.tecnica, args.semilla, args.perfil, juntar=args.pareja)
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
    elif args.orden == "base":
        from dj_auto.motor.base_ritmo import crear_edit

        try:
            crear_edit(cfg, args.sobre, args.canciones, args.compases, args.semilla, args.salida, args.perfil)
        except ValueError as e:
            sys.exit(str(e))
    elif args.orden == "aprendido":
        from dj_auto.motor.aprender import resumen

        from dj_auto.motor import maestros

        print(resumen(cfg), maestros.contar(cfg), sep="\n")
    elif args.orden == "aprender":
        from dj_auto.motor import maestros

        antes = [""]

        def paso(n, total, nombre, etapa, hecho, de):
            if (dice := f"{n}/{total} {nombre}: {etapa}") != antes[0] and etapa != "biblioteca":
                antes[0] = dice
                print(dice, flush=True)

        try:
            r = maestros.aprender_de(cfg, [Path(x) for x in args.archivos] or None, args.perfil, paso=paso)
        except ValueError as e:
            sys.exit(str(e))
        print("" if r["nuevas"] or r["errores"] else "No hay mezclas nuevas. Pon los archivos en mezclas_dj/ y repite.")
        print(maestros.contar(cfg))
        if r["errores"]:
            sys.exit(1)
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
    elif args.orden in ("exportar", "importar"):
        from dj_auto import portatil

        try:
            r = portatil.exportar(cfg, args.archivo, args.genero, args.capas) if args.orden == "exportar" else portatil.importar(cfg, args.archivo)
        except (portatil.ErrorBiblioteca, OSError) as e:
            sys.exit(str(e))
        sys.exit(1 if r.get("errores") else 0)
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
