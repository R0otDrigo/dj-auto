"""Entrenar: arma solo uniones entre canciones, una tras otra, para votarlas rápido.

Aquí el motor puede inventar cosas que nadie ha votado; en la fiesta usa lo que ya gustó. Cada unión es de una pareja distinta y
las parejas reservadas para la prueba a ciegas nunca salen: si se entrenara con ellas, la prueba no probaría nada.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from itertools import count
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto import tecnicas
from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import Biblioteca, genero, utiles
from dj_auto.huella.cancion import preparar
from dj_auto.motor import aprender, estilos, guardadas, gusto, medir, parejas as juntas
from dj_auto.motor.dj import Paso, cercania, unir
from dj_auto.motor.estirar import FS
from dj_auto.motor.mezclar import ensayar, explicar, generar, puntuar, tiempo
from dj_auto.motor.sesion import _simple, ajuste_octava, buscar
from dj_auto.tecnicas.base import muestras_beats

ANTES_S, DESPUES_S = 12, 18


def parejas(cfg: dict, fichas: list[dict], azar, usadas: dict[str, int]) -> list[tuple[dict, dict]]:
    """Todas las parejas permitidas: primero las de tempo cercano y las canciones que menos han salido, con algo de azar.

    Dos géneros que nunca gustan juntos no vuelven a salir, ni dos canciones que la persona dijo que no van: ya se sabe la respuesta.
    """
    aparte, salida, vetadas = aprender.reservadas(cfg), [], juntas.leer(cfg)
    # Con 500 canciones son 250 000 parejas: lo que depende solo del género o de la canción se calcula una vez
    de, nombre = {f["id"]: genero(f) for f in fichas}, {f["id"]: Path(f["ruta"]).stem for f in fichas}
    pares = {(x, y): (estilos.choca(cfg, x, y), 0.3 * estilos.castigo(cfg, x, y)) for x in set(de.values()) for y in set(de.values())}
    for a in fichas:
        for b in fichas:
            x, y = a["id"], b["id"]
            choca, castigo = pares[de[x], de[y]]
            if x != y and not choca and not (vetadas and frozenset((x, y)) in vetadas) and not (aparte and aprender.es_reservada(cfg, {"a": nombre[x], "b": nombre[y], "ids": [x, y]}, None, aparte)):
                salida.append((cercania(a, b, None) - castigo - 0.8 * (usadas.get(x, 0) + usadas.get(y, 0)) + float(azar.uniform(0, 0.8)), a, b))
    return [(a, b) for _, a, b in sorted(salida, key=lambda x: -x[0])]


def orden_tecnicas(cfg: dict, azar, cuantas: int) -> list[str]:
    """Qué técnicas probar: más las que tienen pocos votos y las que gustan."""
    nombres, g = [t.nombre for t in tecnicas.todas()], gusto.por_tecnica(cfg)
    peso = np.array([g.get(n, g.get("", 0.5)) + gusto.curiosidad(cfg, n) for n in nombres])
    return [str(x) for x in azar.choice(nombres, cuantas, p=peso / peso.sum())]


@dataclass
class Union:
    """Una unión lista para escuchar y votar."""

    a: object
    b: object
    paso: Paso              # el cambio entero, al volumen original de A: es lo que se guarda si gusta mucho
    audio: np.ndarray       # lo que se escucha: algo antes, el cambio y algo después
    desde: int              # muestra del cambio en la que empieza `audio`
    dato: dict              # lo mismo que va al reporte


def uniones(cfg: dict, perfil, detector, azar, cuantas: int | None = None, pedidas: list[str] | None = None, exactas=(), fichas: list[dict] | None = None,
            seguir=lambda: True, avisar=print):
    """Entrega cada `Union` apenas está lista. Sin `cuantas`, no termina: elige mirando también los votos recién dados."""
    fichas = utiles(cfg, Biblioteca(carpeta(cfg, "biblioteca")).todas()) if fichas is None else fichas
    usadas, historial, separador, fallas = {}, [], None, 0
    for k in range(cuantas) if cuantas else count():
        nombre = pedidas[k % len(pedidas)] if pedidas else orden_tecnicas(cfg, azar, 1)[0]
        hecha, miradas, armadas = None, 0, 0
        lista = [exactas[k]] if k < len(exactas) else parejas(cfg, fichas, azar, usadas)
        if nombre == "relevo de bases":
            lista = sorted(lista, key=lambda x: cercania(*x, None) > 0.5)
        for fa, fb in lista:
            if not seguir():
                return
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
                    hecha = _union(cfg, a, b, c, r, x, historial)
                    break
            if hecha:
                break
            a.soltar(), b.soltar()
        r = x = None
        if not hecha:
            fallas += 1
            avisar(f"  {nombre}: ninguna pareja cumplió las reglas esta vez")
            if fallas >= 12:
                return
            continue
        a.soltar(), b.soltar()
        fallas = 0
        historial.append(nombre)
        for f in (a, b):
            usadas[f.id] = usadas.get(f.id, 0) + 1
        yield hecha


def _union(cfg: dict, a, b, c, r, x: np.ndarray, historial: list[str]) -> Union:
    c.factores["limpieza"] = medir.limpieza(c.medidas, r, cfg["reglas"])
    aprender.ajustar_gusto(cfg, c)
    c.puntaje, c.factores = puntuar(c, historial, cfg)
    p, q = max(0, r.inicio - ANTES_S * FS), min(len(x), r.fin + DESPUES_S * FS)
    y, borde = x[p:q].copy(), FS // 2
    y[:borde] *= np.linspace(0, 1, borde, dtype=np.float32)[:, None]
    y[-3 * borde:] *= np.linspace(1, 0, 3 * borde, dtype=np.float32)[:, None]
    seg = lambda k: round((k - p) / FS, 2)
    dato = {"a": a.nombre, "b": b.nombre, "ids": [a.id, b.id], "generos": [a.genero, b.genero], "tecnica": c.tecnica.nombre, "descripcion": c.tecnica.descripcion, "beats": c.largo,
            "sale_a": tiempo(a, c.i), "entra_b": tiempo(b, c.j), "puntaje": round(c.puntaje, 3), "factores": {k: round(v, 2) for k, v in c.factores.items()},
            "motivo": explicar(c, 0, 1), "medidas": c.medidas | {"inicio_s": seg(r.inicio), "entrada_s": seg(r.entrada), "fin_s": seg(r.fin), "notas": r.notas, "receta": r.receta}}
    c.medidas = c.medidas | {"inicio": r.inicio, "entrada": r.entrada, "fin": r.fin, "notas": r.notas, "receta": r.receta}
    origen = int(round(muestras_beats(a.huella)[max(0, int(a.huella["frag"][c.i]) - cfg["motor"]["antes_beats"])]))
    union, sigue = unir(r, b.capas.sum(0), r.a.shape[1])
    return Union(a, b, Paso(b, c, r.a.sum(0) + r.b.sum(0), origen, union, sigue, 0.0), y, p, dato)


def crear(cfg: dict, cuantas: int = 5, pedidas: list[str] | None = None, semilla: int | None = None, perfil_pedido=None, avisar=print,
          juntar: list[tuple[str, str]] = ()) -> Path:
    """`juntar`: canciones que deben unirse en las primeras; sirve para repetir una pareja que no gustó."""
    from dj_auto.analisis.beats import DetectorBeats

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    t0, semilla = time.perf_counter(), int(time.time()) % 100000 if semilla is None else semilla
    detector = DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
    fichas = utiles(cfg, Biblioteca(carpeta(cfg, "biblioteca")).todas())
    destino, mezclas = carpeta(cfg, "salidas") / "mezclas" / f"entrenar-{time.strftime('%Y%m%d-%H%M%S')}", []
    exactas = [(buscar(fichas, x), buscar(fichas, y)) for x, y in juntar]
    for fa, fb in exactas:
        m = {"a": Path(fa["ruta"]).stem, "b": Path(fb["ruta"]).stem, "ids": [fa["id"], fb["id"]]}
        if fa["id"] == fb["id"] or aprender.es_reservada(cfg, m):
            raise ValueError("Esa pareja está reservada para la prueba a ciegas o es la misma canción")
    destino.mkdir(parents=True)
    for u in uniones(cfg, perfil, detector, np.random.default_rng(semilla), cuantas, pedidas, exactas, fichas, avisar=avisar):
        archivo = f"{len(mezclas) + 1}-{u.dato['tecnica'].replace(' ', '-')}.wav"
        sf.write(destino / archivo, u.audio, FS, subtype="PCM_16")
        # El cambio entero queda aparte: si en la página se elige guardarlo, se copia tal cual
        guardadas.escribir(cfg, u.a, u.paso, 1.0, destino / "enteras")
        mezclas.append({"archivo": archivo, "entera": guardadas.clave(u.a, u.paso)} | u.dato)
        avisar(f"  {archivo}: {u.a.nombre} > {u.b.nombre}, {u.dato['medidas']['dura_s']} s")
        reporte = {"a": "Entrenamiento", "b": f"{len(mezclas)} uniones", "perfil": perfil.nombre, "semilla": semilla, "segundos": {"total": round(time.perf_counter() - t0, 1)}, "mezclas": mezclas}
        (destino / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1, default=_simple), "utf-8")   # cada unión se puede votar apenas sale
    if not mezclas:
        destino.rmdir()
        raise ValueError("ninguna unión cumplió las reglas; prueba otra vez o agrega más canciones")
    avisar(f"{len(mezclas)} uniones en {destino} ({time.perf_counter() - t0:.0f} s)")
    return destino
