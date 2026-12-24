"""Entrenar: arma solo uniones entre canciones, una tras otra, para votarlas rápido.

Aquí el motor puede inventar cosas que nadie ha votado; en la fiesta usa lo que ya gustó. Cada unión es de una pareja distinta y
las parejas reservadas para la prueba a ciegas nunca salen: si se entrenara con ellas, la prueba no probaría nada.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto import tecnicas
from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import Biblioteca, utiles
from dj_auto.huella.cancion import preparar
from dj_auto.motor import aprender, gusto, medir
from dj_auto.motor.dj import cercania
from dj_auto.motor.estirar import FS
from dj_auto.motor.mezclar import ensayar, explicar, generar, puntuar, tiempo
from dj_auto.motor.sesion import _simple, ajuste_octava, buscar

ANTES_S, DESPUES_S = 12, 18


def parejas(cfg: dict, fichas: list[dict], azar, usadas: dict[str, int]) -> list[tuple[dict, dict]]:
    """Todas las parejas permitidas: primero las de tempo cercano y las canciones que menos han salido, con algo de azar."""
    aparte, salida = aprender.reservadas(cfg), []
    for a in fichas:
        for b in fichas:
            m = {"a": Path(a["ruta"]).stem, "b": Path(b["ruta"]).stem, "ids": [a["id"], b["id"]]}
            if a["id"] != b["id"] and not aprender.es_reservada(cfg, m, None, aparte):
                nota = cercania(a, b, None) - 0.8 * (usadas.get(a["id"], 0) + usadas.get(b["id"], 0)) + float(azar.uniform(0, 0.8))
                salida.append((nota, a, b))
    return [(a, b) for _, a, b in sorted(salida, key=lambda x: -x[0])]


def orden_tecnicas(cfg: dict, azar, cuantas: int) -> list[str]:
    """Qué técnicas probar: más las que tienen pocos votos y las que gustan."""
    nombres, g = [t.nombre for t in tecnicas.todas()], gusto.por_tecnica(cfg)
    peso = np.array([g.get(n, g.get("", 0.5)) + gusto.curiosidad(cfg, n) for n in nombres])
    return [str(x) for x in azar.choice(nombres, cuantas, p=peso / peso.sum())]


def crear(cfg: dict, cuantas: int = 5, pedidas: list[str] | None = None, semilla: int | None = None, perfil_pedido=None, avisar=print,
          juntar: list[tuple[str, str]] = ()) -> Path:
    """`juntar`: canciones que deben unirse en las primeras; sirve para repetir una pareja que no gustó."""
    from dj_auto.analisis.beats import DetectorBeats

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    t0, semilla = time.perf_counter(), int(time.time()) % 100000 if semilla is None else semilla
    azar, usadas, historial, mezclas = np.random.default_rng(semilla), {}, [], []
    detector = DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
    fichas = utiles(cfg, Biblioteca(carpeta(cfg, "biblioteca")).todas())
    destino = carpeta(cfg, "salidas") / "mezclas" / f"entrenar-{time.strftime('%Y%m%d-%H%M%S')}"
    exactas = [(buscar(fichas, x), buscar(fichas, y)) for x, y in juntar]
    for fa, fb in exactas:
        if not any((fa["id"], fb["id"]) == (x["id"], y["id"]) for x, y in parejas(cfg, fichas, azar, usadas)):
            raise ValueError("Esa pareja está reservada para la prueba a ciegas o es la misma canción")
    destino.mkdir(parents=True)
    quiero = [pedidas[k % len(pedidas)] for k in range(cuantas)] if pedidas else orden_tecnicas(cfg, azar, cuantas)
    separador = None
    for k, nombre in enumerate(quiero):
        hecha, miradas, armadas = None, 0, 0
        lista = [exactas[k]] if k < len(exactas) else parejas(cfg, fichas, azar, usadas)
        if nombre == "relevo de bases":
            lista = sorted(lista, key=lambda x: cercania(*x, None) > 0.5)
        for fa, fb in lista:
            if miradas >= 60 or armadas >= 8:
                break
            miradas += 1
            a, separador = preparar(cfg, fa, perfil, separador)
            b, separador = preparar(cfg, fb, perfil, separador, ajuste_octava(fa, fb, cfg["reglas"]["tempo_max"]))
            cs, _, m = generar(a, b, cfg)
            cs = [c for c in cs if c.tecnica.nombre == nombre]
            # Entre las mejores uniones de la pareja, una duración al azar: así se descubre cuál gusta más
            largos = list(dict.fromkeys(c.largo for c in cs))
            orden = [next(c for c in cs if c.largo == n) for n in azar.permutation(largos)[:2]]
            for c in orden + ([c for c in cs if c not in orden][:6] if k < len(exactas) else []):
                r, armadas = ensayar(c, a, b, m, detector, cfg), armadas + 1
                x = c.medidas.pop("audio")
                if not c.rotas:
                    hecha = a, b, c, r, x
                    break
            if hecha:
                break
            a.soltar(), b.soltar()
        if not hecha:
            avisar(f"  {nombre}: ninguna pareja cumplió las reglas esta vez")
            continue
        a, b, c, r, x = hecha
        c.factores["limpieza"] = medir.limpieza(c.medidas, r, cfg["reglas"])
        aprender.ajustar_gusto(cfg, c)
        c.puntaje, c.factores = puntuar(c, historial, cfg)
        historial.append(nombre)
        for f in (a, b):
            usadas[f.id] = usadas.get(f.id, 0) + 1
        p, q = max(0, r.inicio - ANTES_S * FS), min(len(x), r.fin + DESPUES_S * FS)
        y, borde = x[p:q].copy(), FS // 2
        y[:borde] *= np.linspace(0, 1, borde, dtype=np.float32)[:, None]
        y[-3 * borde:] *= np.linspace(1, 0, 3 * borde, dtype=np.float32)[:, None]
        archivo = f"{len(mezclas) + 1}-{nombre.replace(' ', '-')}.wav"
        sf.write(destino / archivo, y, FS, subtype="PCM_16")
        seg = lambda k: round((k - p) / FS, 2)
        mezclas.append({"archivo": archivo, "a": a.nombre, "b": b.nombre, "ids": [a.id, b.id], "tecnica": nombre, "descripcion": c.tecnica.descripcion, "beats": c.largo,
                        "sale_a": tiempo(a, c.i), "entra_b": tiempo(b, c.j), "puntaje": round(c.puntaje, 3), "factores": {k: round(v, 2) for k, v in c.factores.items()},
                        "motivo": explicar(c, 0, 1), "medidas": c.medidas | {"inicio_s": seg(r.inicio), "entrada_s": seg(r.entrada), "fin_s": seg(r.fin), "notas": r.notas, "receta": r.receta}})
        avisar(f"  {archivo}: {a.nombre} > {b.nombre}, {c.medidas['dura_s']} s")
        a.soltar(), b.soltar()
        reporte = {"a": "Entrenamiento", "b": f"{len(mezclas)} uniones", "perfil": perfil.nombre, "semilla": semilla, "segundos": {"total": round(time.perf_counter() - t0, 1)}, "mezclas": mezclas}
        (destino / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1, default=_simple), "utf-8")   # cada unión se puede votar apenas sale
    if not mezclas:
        destino.rmdir()
        raise ValueError("ninguna unión cumplió las reglas; prueba otra vez o agrega más canciones")
    avisar(f"{len(mezclas)} uniones en {destino} ({time.perf_counter() - t0:.0f} s)")
    return destino
