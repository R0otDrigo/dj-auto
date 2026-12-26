"""Motor: genera candidatas, descarta, renderiza, mide y sortea entre las mejores."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from dj_auto import tecnicas
from dj_auto.huella import anclas, ganchos
from dj_auto.motor import aprender, gusto, maestros, medir, oficio
from dj_auto.motor.matriz import ambiente, comparar, zonas
from dj_auto.tecnicas.base import aclarar_voz

FACTORES = ("ritmo", "armonia", "frase", "energia", "voz", "hit", "ambiente", "gusto", "curiosidad")


@dataclass
class Candidata:
    tecnica: object
    i: int
    j: int
    largo: int
    factores: dict
    previo: float
    medidas: dict = field(default_factory=dict)
    rotas: list = field(default_factory=list)
    puntaje: float = 0.0
    motivo: str = ""


def salto_tempo(a: float, b: float) -> float:
    """Cuánto cambia el ritmo que se baila al pasar de un tempo al otro (0.1 = 10 %). El doble o la mitad se bailan igual."""
    if not (a > 0 and b > 0):
        return 0.0
    r = np.log2(b / a)
    return float(2 ** min(abs(r), abs(r - 1), abs(r + 1)) - 1)


def _suma(factores: dict, pesos: dict):
    """Promedio ponderado solo con los factores ya conocidos."""
    return sum(pesos[k] * v for k, v in factores.items()) / sum(pesos[k] for k in factores)


def generar(a, b, cfg: dict, cuidar_coro: bool = True, ceder: bool = True) -> tuple[list[Candidata], dict, object]:
    """Uniones de la matriz cruzadas con las técnicas. Descarta sin renderizar lo que rompe una regla."""
    ha, hb, m, mc, reglas = a.huella, b.huella, comparar(a.huella, b.huella, cfg), cfg["motor"], cfg["reglas"]
    descartes: dict[str, int] = {}
    comunes_reglas = {
        "A sale a mitad de una frase musical": (m.extra["frase_a"] >= mc["frase_minima"])[:, None],
        "B entra a mitad de una frase musical": (m.extra["frase_b"] >= mc["frase_minima"])[None],
    }
    gustos, dj, previas = gusto.por_tecnica(cfg), oficio.referencia(cfg), {}
    mapas = []
    for t in tecnicas.todas():
        for largo in t.largos:
            if t.mezcla_larga and not (a.confiable and b.confiable):
                descartes[f"{t.nombre}: beat o compás poco seguro"] = 1
                continue
            vale = m.permitido.copy()
            sale, entra = t.cruce(largo)
            propias = t.requisitos(ha, hb, m, largo, reglas)
            if cuidar_coro:
                propias["A saldría en pleno coro"] = ~np.any([ganchos.corta_coro(ha, x) for x in t.suelta_a(largo)], 0)[:, None]
                propias["A se iría justo antes de su coro"] = ~ganchos.promete_coro(ha, sale)[:, None]
            for regla, mascara in (comunes_reglas | propias).items():
                falla = vale & ~mascara
                descartes[f"{t.nombre}: {regla}"] = descartes.get(f"{t.nombre}: {regla}", 0) + int(falla.sum())
                vale &= mascara
            f = {k: np.broadcast_to(x, vale.shape) for k, x in t.factores(ha, hb, m, largo).items()}
            # A sale con su momento hit completo y B queda al frente en el suyo, o justo antes
            f["hit"] = 0.5 * ganchos.al_salir(ha, sale)[:, None] + 0.5 * ganchos.al_entrar(hb, entra, mc.get("entrada", "hit"))[None]
            # B entra donde coinciden varias señales de su canción: borde de sección, acordes, graves, borde de su voz
            f["ancla"] = np.broadcast_to(anclas.valor(hb, hb["frag"] + entra)[None], vale.shape)
            f["ambiente"] = ambiente(ha, hb, sale, entra)
            f["gusto"] = np.float64(gustos.get(t.nombre, gustos.get("", 0.5)))
            f["curiosidad"] = np.float64(gusto.curiosidad(cfg, t.nombre))
            if dj:       # se elige canción y punto de corte como lo haría un DJ; al armar el audio se vuelve a medir de verdad
                if entra not in previas:
                    previas[entra] = oficio.previa(ha, hb, m.tempo, 0, entra, dj)
                f["oficio"] = previas[entra]
            if (usual := maestros.gusto_largo(cfg, largo)) is not None:
                f["maestros"] = np.float64(usual)
            mapas.append((t, largo, f, np.where(vale, _suma(f, mc["pesos"]), -np.inf)))
    if not any(np.isfinite(p).any() for *_, p in mapas):
        # Sin salidas buenas, es preferible cortar un coro a quedarse sin mezcla
        return generar(a, b, cfg, False) if cuidar_coro and ceder else ([], descartes, m)

    ca, cb = ha["frag_compas"], hb["frag_compas"]
    comunes = zonas(np.max([p for *_, p in mapas], 0), ca, cb, mc["uniones"], mc["zona_compases"])
    salida = []
    for t, largo, f, p in mapas:
        propias = zonas(p, ca, cb, mc["uniones_por_tecnica"], mc["zona_compases"])
        for i, j in dict.fromkeys(comunes + propias):
            if np.isfinite(p[i, j]) and t.viable(a, b, i, j, largo, cfg):
                salida.append(Candidata(t, i, j, largo, {k: float(x[i, j] if x.ndim else x) for k, x in f.items()}, float(p[i, j])))
    if not salida and cuidar_coro and ceder:
        return generar(a, b, cfg, False)
    return sorted(salida, key=lambda c: -c.previo), descartes, m


def repartir(candidatas: list[Candidata], cuantas: int) -> list[Candidata]:
    """Toma las mejores por turnos de técnica, para no renderizar diez veces lo mismo."""
    grupos: dict[str, list] = {}
    for c in candidatas:
        grupos.setdefault(c.tecnica.nombre, []).append(c)
    salida, vuelta = [], 0
    while len(salida) < cuantas and any(vuelta < len(g) for g in grupos.values()):
        ronda = [g[vuelta] for g in grupos.values() if vuelta < len(g)]
        salida += sorted(ronda, key=lambda c: -c.previo)[: cuantas - len(salida)]
        vuelta += 1
    return salida


def ensayar(c: Candidata, a, b, m, detector, cfg: dict):
    """Arma la mezcla y la mide. Si los golpes no calzan, la corrige, la arma otra vez y la vuelve a medir con las mismas reglas."""
    def armar(cfg: dict):
        r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, cfg)
        if db := aclarar_voz(r, cfg):
            r.notas.append(f"Las melodías bajan hasta {db} dB para que se entienda la voz de B")
        return r

    def con_oficio(r):
        """Solo lo que cumple las reglas se compara con los DJs."""
        c.medidas["salto_tempo"] = round(salto_tempo(float(a.huella["f_bpm"][c.i]), float(b.huella["f_bpm"][c.j])), 4)
        if not c.rotas and (x := oficio.calificar(r, detector, cfg)):
            c.factores["oficio"], c.medidas["oficio"] = x["nota"], x
        return r

    r = armar(cfg)
    c.medidas = medir.medir(r, a, b, detector, cfg)
    c.rotas = medir.reglas_rotas(c.medidas, r, cfg["reglas"])
    if not getattr(c.tecnica, "corregible", False):
        return con_oficio(r)
    ya, med, rotas = {}, c.medidas, c.rotas
    while cambio := medir.correccion(med, rotas, cfg["reglas"], ya):
        ya |= cambio
        otra = armar(cfg | {"motor": cfg["motor"] | ya})
        med = medir.medir(otra, a, b, detector, cfg)
        rotas = medir.reglas_rotas(med, otra, cfg["reglas"])
        if not rotas:
            med["corregida"] = {"antes_ms": c.medidas["separacion_ms"], "movida_ms": round(ya.get("correr", 0) / medir.FS * 1000, 1), "golpe_a_golpe": "pegado" in ya}
            r, c.medidas, c.rotas = otra, med, rotas
    return con_oficio(r)


def puntuar(c: Candidata, historial: list[str], cfg: dict) -> tuple[float, dict]:
    memoria = historial[-cfg["motor"]["memoria_variedad"]:]
    usos = memoria.count(c.tecnica.nombre) * (0.5 if c.tecnica.nombre == "inventada" else 1)  # cada receta ya es distinta
    f = {**c.factores, "variedad": 1 / (1 + 2 * usos)}
    return float(_suma(f, cfg["motor"]["pesos"])), f


def mezclar(a, b, cfg: dict, detector, perfil: str, semilla: int, historial: list[str] | None = None,
            cuantas: int | None = None, distintas: bool = True, avisar=lambda *_: None) -> dict:
    """Devuelve las mezclas elegidas con su audio, el desglose y lo que se descartó."""
    azar, historial = np.random.default_rng(semilla), list(historial or [])
    mc, reglas = cfg["motor"], cfg["reglas"]
    candidatas, descartes, m = generar(a, b, cfg)
    validas, rechazadas = [], []
    for c in repartir(candidatas, mc["renders"][perfil]):
        r = ensayar(c, a, b, m, detector, cfg)
        c.medidas |= {"inicio_s": round(r.inicio / medir.FS, 2), "entrada_s": round(r.entrada / medir.FS, 2),
                      "fin_s": round(r.fin / medir.FS, 2), "notas": r.notas, "receta": r.receta}
        c.factores["limpieza"] = medir.limpieza(c.medidas, r, reglas) if not c.rotas else 0.0
        aprender.ajustar_gusto(cfg, c)
        (rechazadas if c.rotas else validas).append(c)
        if c.rotas:
            c.medidas.pop("audio")
        avisar(f"  {c.tecnica.nombre} {c.largo} beats, A {tiempo(a, c.i)} B {tiempo(b, c.j)}: "
               f"{'RECHAZADA, ' + '; '.join(c.rotas) if c.rotas else 'válida'}")

    elegidas = []
    for _ in range(cuantas or mc["mezclas"]):
        quedan = [c for c in validas if c not in elegidas]
        if distintas:
            usadas = {c.tecnica.nombre for c in elegidas}
            quedan = [c for c in quedan if c.tecnica.nombre not in usadas] or quedan
        if not quedan:
            break
        orden = sorted(((puntuar(c, historial, cfg), c) for c in quedan), key=lambda x: -x[0][0])[: mc["sorteo_entre"]]
        puntos = np.array([p for (p, _), _ in orden])
        prob = np.exp((puntos - puntos.max()) / 0.05)
        k = int(azar.choice(len(orden), p=prob / prob.sum()))
        (puntaje, factores), c = orden[k]
        c.puntaje, c.factores = puntaje, factores
        c.motivo = explicar(c, k, len(orden))
        historial.append(c.tecnica.nombre)
        elegidas.append(c)
    return {"elegidas": elegidas, "rechazadas": rechazadas, "descartes": descartes, "generadas": len(candidatas),
            "renderizadas": len(validas) + len(rechazadas), "semilla": semilla}


def tiempo(c, k: int) -> str:
    s = float(c.huella["tiempos"][c.huella["frag"][k]])
    return f"{int(s // 60)}:{int(s % 60):02d}"


def explicar(c: Candidata, puesto: int, de: int) -> str:
    nombres = {"ritmo": "ritmos parecidos", "armonia": "notas compatibles", "frase": "cae en un cambio de frase",
               "energia": "energía adecuada", "voz": "las voces no se estorban", "hit": "respeta el momento hit de las dos", "ambiente": "sigue el ambiente que se está bailando", "gusto": "técnica que sueles votar buena", "limpieza": "medidas lejos de los límites",
               "variedad": "técnica no usada hace poco", "oficio": "suena como el cambio de un DJ", "ancla": "B entra donde coinciden varias señales de su canción", "maestros": "dura lo que suelen durar los cambios de los DJs", "curiosidad": "técnica nueva que falta probar"}
    # Lo ya probado tiene curiosidad 0: eso no es una debilidad de la mezcla
    orden = sorted(((k, v) for k, v in c.factores.items() if k != "curiosidad" or v > 0.5), key=lambda x: -x[1])
    return (f"A favor: {', '.join(nombres[k] for k, _ in orden[:3])}. Más débil: {orden[-1][0]} ({orden[-1][1]:.2f}). "
            f"Sorteada en el puesto {puesto + 1} de {de}.")
