"""Puntos de anclaje: dónde varias señales de la canción coinciden en que algo termina o empieza.

Idea de DJustify (Hsu y otros, 2026, licencia MIT; ver LICENCIAS.md). En su prueba con 103 personas, casi toda la
ventaja venía de elegir bien el momento del cambio, no del modelo de lenguaje. Ponen cinco capas en una sola línea
de tiempo y juntan lo que cae a menos de 0,6 beat:

1. fin de frase: la voz calla al menos un cuarto de beat y la nota siguiente llega más de 1,5 beats después de la
   última; se lleva al beat siguiente;
2. borde de sección;
3. acordes: vuelve a empezar la vuelta principal, o cambia el acorde después de 6 s quieto;
4. graves: entra la batería o el bajo después de 1,2 s callado y suena al menos 1 s;
5. borde de la voz: empieza o termina un tramo cantado.

Un punto vale más cuantas más capas distintas coinciden: una sola señal se equivoca seguido.
Aquí no hay notas sueltas de la voz: cada tramo cantado termina en una nota de medio beat, el largo típico de una sílaba.
"""

from __future__ import annotations

from collections import Counter

import numpy as np

CAPAS = ("frase", "seccion", "acordes", "graves", "voz")
JUNTAR = 0.6          # beats: eventos más cerca que esto son el mismo punto
PASOS = 4             # pasos de voz por beat
NOTA = 2              # pasos: la última sílaba de un tramo cantado
BAJO, MELODIA, BATERIA = 1, 2, 0


def _segundos_por_beat(h: dict) -> np.ndarray:
    t = np.asarray(h["tiempos"], float)
    return np.diff(np.append(t, t[-1] + 60 / h["bpm"]))


def _suena(h: dict, capa: int) -> np.ndarray:
    """Por beat: True si la capa suena. Como DJustify: más de un cuarto del nivel típico (percentil 75), unos 12 dB menos."""
    d = np.asarray(h["db"][:, capa], float)
    vivo = d[d > -90]
    if not len(vivo):
        return np.zeros(len(d), bool)
    return d > max(np.percentile(vivo, 75) - 12.04, -80)


def _tramos(x: np.ndarray) -> np.ndarray:
    borde = np.diff(np.r_[0, x.astype(np.int8), 0])
    return np.stack([np.flatnonzero(borde == 1), np.flatnonzero(borde == -1)], 1)


def fin_de_frase(h: dict) -> list[float]:
    """Beats donde termina una frase cantada, llevados al beat siguiente si está a menos de 0,6 beat."""
    t = _tramos(np.asarray(h["voz_pasos"]) >= 0.5)
    if not len(t):
        return []
    previo = 0.05 / float(np.median(_segundos_por_beat(h)))
    salida = []
    for (s, e), (s2, _) in zip(t[:-1], t[1:]):
        callada, entre = (s2 - e) / PASOS, (s2 - max(s, e - NOTA)) / PASOS
        if callada < 0.25 or entre <= 1.5:
            continue
        fin = e / PASOS
        siguiente = np.ceil(fin - previo)
        salida.append(float(siguiente) if siguiente - fin <= JUNTAR else fin)
    return salida + [t[-1, 1] / PASOS]


def bordes_de_seccion(h: dict) -> list[float]:
    c = h["compases"]
    return [float(c[s["desde"]]) for s in h.get("secciones", [])[1:] if s["desde"] < len(c)]


def entradas_graves(h: dict) -> list[float]:
    """Beats donde entra la batería o el bajo tras 1,2 s callados, si luego suenan al menos 1 s."""
    dur, salida = _segundos_por_beat(h), set()
    for capa in (BATERIA, BAJO):
        suena = _suena(h, capa)
        for i, j in _tramos(suena):
            callado = 0.0
            k = i - 1
            while k >= 0 and not suena[k]:
                callado += dur[k]
                k -= 1
            if dur[i:j].sum() >= 1.0 and callado >= 1.2:
                salida.add(float(i))
    return sorted(salida)


def _celdas(h: dict) -> list[tuple[int, int, int]]:
    """Medio compás por celda con su acorde; -1 si no suenan ni el bajo ni la melodía."""
    c, n = list(h["compases"]), len(h["tiempos"])
    armonia = _suena(h, BAJO) | _suena(h, MELODIA)
    acorde, peso = np.asarray(h["acorde"]), np.asarray(h["confianza_acorde"], float)
    celdas = []
    for a, b in zip(c, c[1:] + [n]):
        mitad = a + max(1, (b - a) // 2)
        for p, q in ((a, mitad), (mitad, b)):
            if q <= p:
                continue
            if not armonia[p:q].any():
                celdas.append((p, q, -1))
                continue
            votos = np.bincount(acorde[p:q], weights=peso[p:q] + 1e-6, minlength=24)
            celdas.append((p, q, int(votos.argmax())))
    return celdas


def _vuelta(celdas: list[tuple[int, int, int]]) -> list[float]:
    """Dónde vuelve a empezar la vuelta de acordes que más se repite (4 u 8 celdas), sin contar las que se pisan."""
    seq, mejor = [x[2] for x in celdas], (0.0, [])
    for n in (4, 8):
        grupos = Counter(tuple(seq[i:i + n]) for i in range(len(seq) - n + 1) if -1 not in seq[i:i + n])
        ranking = [g for g, _ in grupos.most_common(12) if len(set(g)) >= 2]
        if not ranking:
            continue
        donde, ultimo = [], -n
        for i in range(len(seq) - n + 1):
            if tuple(seq[i:i + n]) == ranking[0] and i >= ultimo + n:
                donde.append(i)
                ultimo = i
        cubre = len(donde) * n / max(len(seq), 1)
        if cubre > mejor[0]:
            mejor = (cubre, [float(celdas[i][0]) for i in donde])
    return mejor[1]


def eventos_de_acordes(h: dict) -> list[float]:
    celdas = _celdas(h)
    if not celdas:
        return []
    dur = np.cumsum(np.r_[0, _segundos_por_beat(h)])
    tramos = [list(celdas[0])]
    for p, q, x in celdas[1:]:
        if x == tramos[-1][2]:
            tramos[-1][1] = q
        else:
            tramos.append([p, q, x])
    cambios = [float(c[0]) for p, c in zip(tramos, tramos[1:]) if c[2] >= 0 and p[2] >= 0 and dur[p[1]] - dur[p[0]] >= 6.0]
    return sorted(set(cambios + _vuelta(celdas)))


def bordes_de_voz(h: dict) -> list[float]:
    f = np.asarray(h.get("frases", np.zeros((0, 2))), float).reshape(-1, 2)
    t = np.asarray(h["tiempos"], float)
    return sorted(set(np.interp(f.ravel(), t, np.arange(len(t))).round(2).tolist()))


def capas(h: dict) -> dict[str, list[float]]:
    return {"frase": fin_de_frase(h), "seccion": bordes_de_seccion(h), "acordes": eventos_de_acordes(h),
            "graves": entradas_graves(h), "voz": bordes_de_voz(h)}


def consenso(h: dict) -> list[tuple[float, tuple[str, ...]]]:
    """Puntos (beat, capas que coinciden). Si hay un fin de frase, manda su momento: es cuando termina la línea."""
    puntos = sorted((t, k) for k, v in capas(h).items() for t in v)
    grupos: list[dict] = []
    for t, k in puntos:
        if grupos and t - grupos[-1]["ultimo"] <= JUNTAR and t - grupos[-1]["primero"] <= 2 * JUNTAR:
            grupos[-1]["capas"].setdefault(k, []).append(t)
            grupos[-1]["ultimo"] = t
        else:
            grupos.append({"primero": t, "ultimo": t, "capas": {k: [t]}})
    salida = []
    for g in grupos:
        momento = g["capas"].get("frase") or [x for v in g["capas"].values() for x in v]
        salida.append((float(np.median(momento)), tuple(k for k in CAPAS if k in g["capas"])))
    return salida


def fuerza(h: dict) -> np.ndarray:
    """Por beat: cuántas capas coinciden en un punto que cae en ese beat. Se calcula una vez por canción."""
    if "anclas" not in h:
        f = np.zeros(len(h["tiempos"]), np.int8)
        for t, k in consenso(h):
            b = int(round(t))
            if 0 <= b < len(f):
                f[b] = max(f[b], len(k))
        h["anclas"] = f
    return h["anclas"]


def valor(h: dict, beats) -> np.ndarray:
    """De 0 a 1 para cortar en esos beats: tres capas o más valen 1; un beat corrido vale la mitad."""
    f = fuerza(h).astype(float)
    b = np.clip(np.asarray(beats, int), 0, len(f) - 1)
    vecino = np.maximum(f[np.clip(b - 1, 0, len(f) - 1)], f[np.clip(b + 1, 0, len(f) - 1)])
    return np.maximum(np.minimum(f[b], 3) / 3, 0.5 * np.minimum(vecino, 3) / 3)
