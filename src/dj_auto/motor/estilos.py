"""Qué géneros combinan, sacado de los votos. Con pocos votos no opina: castiga solo lo que ya salió mal varias veces.

Una mala entre dos géneros que nunca gustan juntos no dice nada de la técnica: el problema era la pareja.
"""

from __future__ import annotations

from dj_auto.ficha import plano
from dj_auto.motor import aprender, maestros

PRUDENCIA = 4      # votos imaginarios al promedio de las mezclas entre géneros distintos
MINIMO = 4         # con menos votos no se dice que dos géneros no combinan
_cache: dict[int, tuple] = {}


def clave(ga: str, gb: str) -> frozenset:
    return frozenset((plano(ga), plano(gb)))


def tabla(cfg: dict) -> tuple[dict[frozenset, tuple[int, int]], float, float]:
    """(buenas, total) de cada pareja de géneros, lo que gusta mezclar dentro de un género y entre géneros distintos."""
    votos = aprender.recordar(cfg)
    if _cache.get(0, (None,))[0] is votos:
        return _cache[0][1]
    por: dict[frozenset, tuple[int, int]] = {}
    for x in votos:
        if x.get("generos") and all(x["generos"]):
            k = clave(*x["generos"])
            b, n = por.get(k, (0, 0))
            por[k] = b + (x["buena"] and not x.get("no_van")), n + 1     # si no van juntas, es un punto en contra de esos géneros
    suma = lambda iguales: [sum(v[c] for k, v in por.items() if (len(k) == 1) == iguales) for c in (0, 1)]
    (b1, n1), (b2, n2) = suma(True), suma(False)
    propio = (b1 + 3) / (n1 + 6)
    r = por, propio, (b2 + 3 * propio) / (n2 + 3)
    _cache[0] = votos, r
    return r


def gusta(cfg: dict, ga: str, gb: str) -> float:
    """Probabilidad estimada de que guste una mezcla entre esos géneros."""
    por, propio, cruzado = tabla(cfg)
    if not ga or not gb or plano(ga) == plano(gb):
        return propio
    b, n = por.get(clave(ga, gb), (0, 0))
    if n < MINIMO:     # sin votos propios, cuenta que los DJs junten esos géneros
        veces = min(MINIMO - n, maestros.juntan(cfg)[clave(ga, gb)] // 3)
        b, n = b + veces, n + veces
    return (b + PRUDENCIA * cruzado) / (n + PRUDENCIA)


def castigo(cfg: dict, ga: str, gb: str) -> float:
    """0 si combinan tan bien como dos del mismo género; se acerca a 1 si nunca gustan juntos."""
    propio = tabla(cfg)[1]
    return max(0.0, 1 - gusta(cfg, ga, gb) / propio)


def choca(cfg: dict, ga: str, gb: str) -> tuple[int, int] | None:
    """(buenas, total) si ya hay suficientes votos para decir que no combinan."""
    b, n = tabla(cfg)[0].get(clave(ga or "", gb or ""), (0, 0))
    return (b, n) if n >= MINIMO and castigo(cfg, ga, gb) > 0.5 else None


def malas(cfg: dict) -> list[dict]:
    """Los géneros que ya se sabe que no combinan, con su nombre para leer."""
    nombres = {plano(g): g for x in aprender.recordar(cfg) for g in x.get("generos") or () if g}
    r = []
    for k in tabla(cfg)[0]:
        if len(k) == 2 and (n := choca(cfg, *k)):
            a, b = sorted(nombres[x] for x in k)
            r.append({"a": a, "b": b, "buenas": n[0], "total": n[1]})
    return sorted(r, key=lambda x: -x["total"])


def culpa_de_la_pareja(cfg: dict, x: dict) -> bool:
    """`x`: un voto recordado. Verdadero si no enseña nada sobre la técnica."""
    if x.get("no_van"):
        return not x["buena"]       # la persona dijo de quién fue la culpa; si aun así le gustó la mezcla, la técnica se lleva el mérito
    return bool(x.get("generos") and choca(cfg, *x["generos"]))
