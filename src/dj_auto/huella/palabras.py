"""Palabras cantadas con su lugar en la canción. Solo las usa la técnica "misma palabra"; sin ellas, el resto funciona igual."""

from __future__ import annotations

import re

import numpy as np

from dj_auto.ficha import plano

# No dicen nada por sí solas: unirse en un "que" no se nota
VACIAS = set("""a al ante asi aun aunque como con cual cuando de del desde donde e el ella ellos en entre era eres es esa ese eso esta estan estar estas
este esto estoy fue ha hacia han has hasta hay he la las le les lo los mas me mi mis muy ni no nos o os para pero por porque pues que quien se sea ser si sin
sobre solo son soy su sus tal tan te ti tu tus u un una uno unos va vas voy y ya yo
an and are at be but by can do for from have i if in is it its just me my not of on or so that the they this to was we were what when will with you your""".split())
SALIDA = (1.0, 0.7)            # la última palabra de A vale más que la penúltima
LLEGADA = (1.0, 0.85, 0.7)     # y la primera de B, más que la tercera
ANTES, DESPUES = 8, 6          # beats alrededor de la unión donde se busca
ARRANQUE = 4                   # beats que la voz de B puede empezar antes del uno, como en "la | noche"
AJUSTE_S = 0.5                 # Whisper se corre un poco: el borde de una frase, medido en la voz, manda si está así de cerca


def raiz(palabra: str) -> str:
    """Para comparar: sin tildes, sin letras repetidas y sin plural. Vacía si la palabra no sirve."""
    p = re.sub(r"[^a-z]", "", plano(palabra).replace("ñ", "n"))
    if p in VACIAS:
        return ""
    p = re.sub(r"(.)\1+", r"\1", p)
    p = p[:-1] if len(p) > 4 and p.endswith("s") else p
    return p if len(p) >= 3 and p not in VACIAS else ""


def colocar(huella: dict, crudas: list[dict], prob_minima: float) -> dict:
    """Pasa las palabras de segundos a beats. Las dudosas se quedan como lugar ocupado, pero no sirven para unir."""
    t = huella["tiempos"]
    filas = sorted((float(w["inicio"]), max(float(w["fin"]), float(w["inicio"]) + 0.05), raiz(w["palabra"]) if w["prob"] >= prob_minima else "")
                   for w in crudas if w["palabra"].strip())
    x = np.array([f[:2] for f in filas], float).reshape(-1, 2)
    for p, q in huella.get("frases", ()) if len(x) else ():
        i, j = int(np.abs(x[:, 0] - p).argmin()), int(np.abs(x[:, 1] - q).argmin())
        if abs(x[i, 0] - p) <= AJUSTE_S and p < x[i, 1] - 0.05:
            x[i, 0] = p
        if abs(x[j, 1] - q) <= AJUSTE_S and q > x[j, 0] + 0.05:
            x[j, 1] = q
    return {"palabras": {"raiz": [f[2] for f in filas], "beat": np.interp(x, t, np.arange(len(t)))}}


def _al_salir(h: dict) -> list[list[tuple[str, int, float]]]:
    """Por fragmento de A: sus últimas palabras antes de la unión."""
    p, salida = h["palabras"], []
    for k in h["frag"]:
        n = int(np.searchsorted(p["beat"][:, 0], k - 0.25))
        cerca = []
        for resta, vale in enumerate(SALIDA):
            i = n - 1 - resta
            if i >= 0 and p["raiz"][i] and k - ANTES <= p["beat"][i, 0] and p["beat"][i, 1] <= k + 0.5:
                cerca.append((p["raiz"][i], i, vale))
        salida.append(cerca)
    return salida


def _al_entrar(h: dict) -> list[list[tuple[str, int, float, float]]]:
    """Por fragmento de B: sus primeras palabras y los beats, desde la unión, en que se abre su voz (negativo si arranca antes)."""
    p, salida = h["palabras"], []
    x = p["beat"]
    empieza = np.r_[True, x[1:, 0] - x[:-1, 1] >= 0.5][: len(x)]   # viene de un silencio: ahí se puede abrir la voz sin cortar nada
    for k in h["frag"]:
        justo = int(np.searchsorted(x[:, 0], k - 0.15))
        antes = [n for n in range(int(np.searchsorted(x[:, 0], k - ARRANQUE)), justo) if empieza[n]]
        # Si una frase cruza la unión, B la canta desde su comienzo
        n = antes[-1] if antes and x[justo - 1, 1] >= k - 1 else justo
        abre = min(0.0, float(x[n, 0] - k)) if n < len(x) else 0.0
        salida.append([(p["raiz"][i], i, vale, abre) for i, vale in enumerate(LLEGADA, n) if i < len(x) and p["raiz"][i] and x[i, 0] <= k + DESPUES])
    return salida


def _fuerza(ha: dict, hb: dict, i: int, ia: int, va: float, j: int, ib: int, vb: float) -> float:
    """De 0 a 1. Vale más una palabra larga, pegada a la unión y cantada en el mismo lugar del beat en las dos."""
    pa, pb = ha["palabras"], hb["palabras"]
    x, y = float(pa["beat"][ia, 0] - ha["frag"][i]), float(pb["beat"][ib, 0] - hb["frag"][j])
    corre = abs((y - x + 0.5) % 1 - 0.5) * 2
    lejos = min(1.0, max(0.0, y - x - 4) / 8)
    return va * vb * (0.6 + 0.4 * min(1.0, len(pa["raiz"][ia]) / 6)) * (1 - 0.3 * corre) * (1 - 0.3 * lejos)


def cruces(ha: dict, hb: dict) -> dict[tuple[int, int], tuple[float, int, int, float]]:
    """Uniones donde las dos cantan la misma palabra: (fragmento de A, fragmento de B) -> (fuerza, palabra de A, palabra de B, beats en que se abre B)."""
    if not ha.get("palabras") or not hb.get("palabras"):
        return {}
    donde: dict[str, list[tuple[int, int, float, float]]] = {}
    for j, lista in enumerate(_al_entrar(hb)):
        for r, ib, vb, abre in lista:
            donde.setdefault(r, []).append((j, ib, vb, abre))
    mejor: dict[tuple[int, int], tuple[float, int, int, float]] = {}
    for i, lista in enumerate(_al_salir(ha)):
        for r, ia, va in lista:
            termina = float(ha["palabras"]["beat"][ia, 1] - ha["frag"][i])
            for j, ib, vb, abre in donde.get(r, ()):
                if termina > abre + 0.5:   # las dos voces se pisarían
                    continue
                f = _fuerza(ha, hb, i, ia, va, j, ib, vb)
                if f > mejor.get((i, j), (0.0,))[0]:
                    mejor[i, j] = f, ia, ib, abre
    return mejor


def matriz(ha: dict, hb: dict) -> np.ndarray:
    m = np.zeros((len(ha["frag"]), len(hb["frag"])))
    for (i, j), (f, *_) in cruces(ha, hb).items():
        m[i, j] = f
    return m
