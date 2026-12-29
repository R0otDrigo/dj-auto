"""Fusión por pistas: las dos canciones se desarman y sus instrumentos se relevan sobre una base que no para.

Se arma una pista aparte, el puente, de 8 a 16 compases. Arranca con la batería y el bajo de A, que siguen sonando después
de su hit (en vivo o en vuelta), y su tempo camina poco a poco hasta el de B. Mientras tanto cada instrumento de B va tomando
el lugar del suyo: primero los platillos, luego la melodía, después el bombo y el bajo, y al final la voz. Nadie corta a nadie.

El motor no usa un orden fijo: inventa cientos de planes para cada pareja y se queda con el que mejor suena según la energía
real de cada instrumento. Los planes votados buenos son padres de los siguientes.
"""

from __future__ import annotations

import zlib

import numpy as np

from dj_auto.huella import voz as v
from dj_auto.motor import aprender, maestros
from dj_auto.motor.estirar import deformar
from dj_auto.tecnicas import base as t
from dj_auto.tecnicas import piezas
from dj_auto.tecnicas.base import MUDO_S, sin_cantante, voz_seguida
from dj_auto.tecnicas.inventada import agudos_capas, barrido, cambio_real, energia_capas, falta_frase, redoble

ANTES, CRUCE = int(0.008 * t.FS), int(0.005 * t.FS)   # las vueltas se cruzan justo antes del golpe
COLA = 1                    # compases de A que se preparan después del puente
POSTERIOR = 8               # beats de A sin tocar que se incluyen antes del puente
LLEGADA = 32                # beats en que B termina de llegar a su tempo si el puente no alcanzó
PLANES = 600
VOZ_VA = 0.6                # desde aquí la voz de A puede ir sobre las notas de B
FILTROS, REMATES, ECOS = ("ninguno", "sube"), ("ninguno", "subida", "redoble"), ("no", "si")
AIRES = ("no", "medio", "compas")      # cuánto calla el bajo de A antes de que entre el de B: 0, 2 o 4 beats
CAMPOS = ("base", "percusion", "bajo", "sale", "baja", "entra", "sube", "calla", "voz", "vuelta_a", "vuelta_b")
PESOS = {"energia": 0.5, "salto": 0.6, "choque": 4.0, "acordes": 1.5, "juntas": 2.0, "desnuda": 0.8, "suelta": 3.0,
         "prepara": 0.6, "relevo": 1.0, "frase": 0.5, "prisa": 1.0, "seca": 0.6, "mudo": 2.5, "cierre": 0.4, "pulso": 4.0}


# --- Pista aparte: compases de una canción, uno tras otro ---

def golpes(c, cfg: dict) -> np.ndarray:
    """Muestra de cada beat. Con `pegado`, cada uno va al golpe real de la batería: sirve en música tocada en vivo."""
    if not cfg["motor"].get("pegado"):
        return t.muestras_beats(c.huella)
    if "_pegados" not in c.__dict__:
        c.__dict__["_pegados"] = np.maximum.accumulate(t.seguir_golpes(c)) * t.FS
    return c.__dict__["_pegados"]


def secuencia(c, capas: slice, compases: list[int], beats: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Junta compases de una canción (cada uno por su primer beat). Los seguidos quedan intactos; entre saltos hay un cruce corto.

    Devuelve (canales, muestras) y la muestra de cada beat. Lo que cae fuera de la canción es silencio.
    """
    x, medio, tramos = c.capas[capas], float(np.median(np.diff(beats))), []
    for k in compases:
        vale = k >= 0 and k + 4 < len(beats)
        if vale and tramos and tramos[-1][0] is not None and tramos[-1][0] + 4 * tramos[-1][1] == k:
            tramos[-1][1] += 1
        else:
            tramos.append([k if vale else None, 1])
    margen = t.FS // 2
    largos = [int(round(beats[k + 4 * n]) - round(beats[k])) if k is not None else int(round(4 * n * medio)) for k, n in tramos]
    y, marcas, pos = np.zeros((len(x), margen + sum(largos) + margen, 2), np.float32), [], margen
    sube = (np.arange(CRUCE, dtype=np.float32) / CRUCE)[:, None]
    for m, ((k, n), largo) in enumerate(zip(tramos, largos)):
        if k is None:
            marcas += [pos + b * medio for b in range(4 * n)]
        else:
            ini = int(round(beats[k]))
            marcas += list(pos + beats[k: k + 4 * n] - beats[k])
            p = ini - (margen if m == 0 else ANTES)                                    # antes del primero sigue la canción
            q = ini + largo + (margen if m == len(tramos) - 1 else CRUCE - ANTES)
            p0, q0 = max(0, p), min(x.shape[1], q)
            trozo = x[:, p0:q0].copy()
            if m:
                trozo[:, :CRUCE] *= sube
            if m < len(tramos) - 1:
                trozo[:, -CRUCE:] *= 1 - sube
            d = pos + p0 - ini
            y[:, d: d + trozo.shape[1]] += trozo
        pos += largo
    marcas.append(float(pos))
    return y.transpose(0, 2, 1).reshape(2 * len(x), -1), np.array(marcas)


def montar(c, grupos: dict[tuple[int, int], list[int]], rejilla: np.ndarray, total: int, cfg: dict, corte: int = 0) -> np.ndarray:
    """Las 4 pistas de una canción sobre la rejilla. `grupos`: (primera pista, última + 1) y sus compases."""
    salida, hechos = np.zeros((4, total, 2), np.float32), {}
    for pistas, compases in grupos.items():   # las que usan los mismos compases se estiran juntas: es más rápido y quedan en fase
        hechos.setdefault(tuple(compases), []).append(pistas)
    for compases, juntas in hechos.items():
        cuales = [k for p, q in juntas for k in range(p, q)]
        x, marcas = secuencia(c, cuales, list(compases), golpes(c, cfg))
        n = min(len(marcas), len(rejilla))
        y = deformar(x, marcas[:n], rejilla[:n], cfg["motor"]["error_segmento_ms"], corte=corte)
        p = int(np.round(rejilla[0]))
        y = y[:, max(0, -p): total - p]
        salida[cuales, max(0, p): max(0, p) + y.shape[1]] = y.reshape(len(cuales), 2, -1).transpose(0, 2, 1)
    return salida


def mejor_vuelta(h: dict, desde: int, hasta: int) -> tuple[int, int] | None:
    """El trozo que mejor sirve de base entre dos beats: 4 compases (o 2) con batería fuerte y pareja. Devuelve (beat, compases)."""
    golpe, mejor = h["db"][:, t.BATERIA], None
    for n in (4, 2):
        for k in range(desde, hasta - 4 * n + 1, 4):
            if k < 0 or k + 4 * n >= len(h["unos"]) or not h["unos"][k: k + 4 * n + 1: 4].all():
                continue
            x = golpe[k: k + 4 * n].reshape(n, 4).mean(1)
            nota = float(x.mean() - 0.7 * np.ptp(x)) + (1.0 if n == 4 else 0.0)
            if mejor is None or nota > mejor[0]:
                mejor = nota, k, n
    return mejor and (mejor[1], mejor[2])


# --- El tempo ---

def camino(razon: float, puente: int, entra_b: int, sale_a: int, tope: float) -> np.ndarray | None:
    """Parte del cambio de tempo ya hecha en cada compás (0 = tempo de A, 1 = tempo de B). None si no alcanza.

    Ninguna canción se estira más que `tope` mientras se oye: si los tempos están lejos, se encuentran a mitad de camino.
    Si A suena hasta el final, puede terminar en menos de 1: lo que falta lo camina B sola después de quedar al frente.
    """
    lejos = abs(np.log(razon))
    x = np.arange(puente + 1)
    if lejos < 1e-6:
        return x / puente
    q = 0.94 * np.log1p(tope) / lejos      # hasta aquí llega cada una; con algo de margen para la medida
    b, a = max(entra_b / puente, 1 - q), min(sale_a / puente, q)
    if entra_b >= sale_a:                  # no se pisan: cada una va a su tempo mientras suena
        return np.interp(x, [0, sale_a, max(entra_b, sale_a + 1e-3), puente], [0, min(a, 1), max(b, a), 1]) if a >= 0 else None
    if b > a:
        if 1 - q > q:
            return None
        b = a = float(np.clip((a + b) / 2, 1 - q, q))
    return np.maximum.accumulate(np.interp(x, [0, max(entra_b, 1e-3), max(sale_a, entra_b + 1e-3), max(puente, sale_a + 2e-3)], [0, b, a, 1]))


def hacer_rejilla(ta: np.ndarray, tb: np.ndarray, k: int, kb: int, puente: int, ruta: np.ndarray, despues: int, inicio: float) -> tuple[np.ndarray, np.ndarray]:
    """Muestra de cada beat del puente (y un poco más) y de cada beat de B desde que queda al frente."""
    pa, pb = (float(np.mean(np.diff(x[max(0, q - 8): q + 9]))) for x, q in ((ta, k), (tb, kb)))
    n = np.arange(4 * puente) + 0.5
    pasos = pa * np.exp(np.interp(n / 4, np.arange(puente + 1), ruta) * np.log(pb / pa))
    rejilla = inicio + np.concatenate([[0.0], np.cumsum(pasos)])
    # B llega a su tempo de a poco, aunque el puente haya terminado antes
    n = np.arange(min(despues, len(tb) - 1 - kb))
    falta = (1 - ruta[-1]) * np.log(pa / pb) * np.clip(1 - (n + 1) / LLEGADA, 0, 1)
    return rejilla, rejilla[-1] + np.concatenate([[0.0], np.cumsum(np.diff(tb[kb: kb + len(n) + 1]) * np.exp(falta))])


# --- Inventar el plan ---

def cierres_de(h: dict, k: int, beats: int, oidas: bool = False) -> np.ndarray:
    """Beats desde `k` donde A puede callar sin cortar una frase. El 0 es callar ya, si no está cantando.

    `oidas`: con las frases como se oyen, sin callar en una pausa corta dentro de la línea. Lo usa el relevo de bases,
    donde A se calla y B tarda en cantar; en las otras fusiones B puede cantar enseguida y esa pausa sirve.
    """
    if len(h["frases"]) == 0:
        return np.zeros(1)
    frases = v.como_se_oyen(h["frases"], 60 / h["bpm"]) if oidas else h["frases"]
    x = np.interp(frases, h["tiempos"], np.arange(len(h["tiempos"]))) - k
    en_medio = ((x[:, 0] < -2.5) & (x[:, 1] > 0.12)).any()      # lo mismo que acepta `salida_posible`
    fines = x[(x[:, 1] >= 1) & (x[:, 1] <= beats), 1]
    if en_medio and not len(fines):
        fines = x[(x[:, 0] < 0) & (x[:, 1] > 0), 1]
    return fines if en_medio else np.r_[0.0, fines]


def turnos(ha: dict, hb: dict, k: int, kb: int, puente: int, cierres: np.ndarray, calla_b: bool = False) -> dict:
    """Quién canta en cada compás según dónde calla A y desde dónde se deja cantar a B, y cuántos segundos nadie canta.

    `calla_b`: los acordes de B van en vuelta y su voz no puede ir encima: canta desde que queda al frente.
    """
    n = 4 * puente
    oye = lambda h, i, j: np.array([h["voz_beat"][q] if 0 <= q < len(h["voz_beat"]) else 0.0 for q in range(i, j)])
    a, b, luego = oye(ha, k, k + n), oye(hb, kb - n, kb), oye(hb, kb, kb + 32)
    hay_b = len(hb["frases"]) and not calla_b
    inicios = np.interp(hb["frases"][:, 0], hb["tiempos"], np.arange(len(hb["tiempos"]))) - (kb - n) if hay_b else np.zeros(0)
    i, por_compas = np.arange(n), lambda x: x.reshape(puente, 4).mean(1)
    canta_a, canta_b, mudo = np.zeros((len(cierres), puente)), np.zeros((len(cierres), puente + 1, puente)), np.zeros((len(cierres), puente + 1))
    for e, fin in enumerate(cierres):
        de_a = a * (i < fin)
        canta_a[e] = por_compas(de_a)
        for v in range(puente + 1):
            sirven = inicios[(inicios >= max(4 * v, fin - 0.25)) & (inicios < n)]
            de_b = b * (i >= np.floor(sirven.min())) if len(sirven) else np.zeros(n)
            canta_b[e, v] = por_compas(de_b)
            suena = np.r_[np.maximum(de_a, de_b), luego] > 0.4
            borde = np.flatnonzero(np.diff(np.r_[True, suena, True].astype(int)))
            largos = [q - p for p, q in zip(borde[::2], borde[1::2]) if p < n]
            mudo[e, v] = max(largos, default=0) * 60 / ha["bpm"]
    aire = np.array([min([x for x in np.interp(ha["frases"][:, 0], ha["tiempos"], np.arange(len(ha["tiempos"]))) - k - fin if x > -0.1] or [8.0]) for fin in cierres]) if len(ha["frases"]) else np.full(len(cierres), 8.0)
    return {"cierres": np.asarray(cierres, float), "canta_a": canta_a, "canta_b": canta_b, "mudo": mudo, "aire": aire}


def callar(plan_calla, cierres: np.ndarray, tope) -> np.ndarray:
    """El cierre más parecido al que pide el plan, sin pasar de `tope` beats."""
    i = np.abs(np.atleast_1d(plan_calla)[:, None] * 4 - cierres[None]).argmin(1)
    return np.maximum(0, np.minimum(i, np.searchsorted(cierres, np.broadcast_to(tope, i.shape) + 1e-6, side="right") - 1))


def notas(p: dict, d: dict, w: dict) -> np.ndarray:
    """Puntaje de cada plan. `p`: columnas con los planes; `d`: energía por compás de cada instrumento y datos de la pareja."""
    n, c = d["puente"], np.arange(d["puente"])[None] + 0.5
    col = lambda k: p[k][:, None]
    de_a, de_b = c < col("base"), c >= col("base")
    cede = np.clip((col("base") + col("percusion") - c) / np.maximum(1, col("percusion")), 0, 1) * de_b * (col("percusion") > 0)
    asoma = np.clip((c - col("base") + col("percusion")) / np.maximum(1, col("percusion")), 0, 1) * de_a * (col("percusion") > 0)
    va = np.clip((col("sale") - c) / col("baja"), 0, 1)
    vb = np.clip((c - col("entra")) / col("sube"), 0, 1)
    bajo_a, bajo_b = c < col("bajo"), c >= col("bajo")
    x = d["turnos"]
    e = callar(p["calla"], x["cierres"], 4 * d["puente"])
    canta_a, canta_b = x["canta_a"][e], x["canta_b"][e, p["voz"]]
    ga = np.where(col("vuelta_a") > 0, d["golpe_a_vuelta"][None], d["golpe_a"][None])
    gb = np.where(col("vuelta_b") > 0, d["golpe_b_vuelta"][None], d["golpe_b"][None])
    ma, mb, vz_a, vz_b = va ** 2 * d["melodia_a"][None], vb ** 2 * d["melodia_b"][None], canta_a * d["voz_a"][None], canta_b * d["voz_b"][None]
    ea = ga * (de_a + 0.12 * cede) + bajo_a * d["bajo_a"][None] + ma + vz_a
    eb = gb * (de_b + 0.12 * asoma) + bajo_b * d["bajo_b"][None] + mb + vz_b
    total = ea + eb + 1e-9
    db = 10 * np.log10(total)
    previo = np.concatenate([np.full((len(db), 1), d["antes"]), db, np.full((len(db), 1), d["despues"])], 1)
    r = -w["energia"] * np.maximum(0, np.abs(db - d["meta"][None]) - 1.5).mean(1)
    r -= w["salto"] * np.maximum(0, np.abs(np.diff(previo, axis=1)) - 2.0).mean(1)
    tenso, tensa_voz = max(0.0, 0.85 - d["armonia"]), max(0.0, 0.85 - d["armonia_voz"])
    r -= w["choque"] * ((tenso * np.minimum(ma, mb) + tensa_voz * np.minimum(vz_a, mb)) / total).mean(1) * 3
    # Los acordes viven en el bajo: una melodía sobre el bajo de la otra canción solo va si las notas se llevan bien
    r -= w["acordes"] * (tenso * (bajo_a * vb * (mb > 0.02 * total) + bajo_b * va) + tensa_voz * bajo_b * (vz_a > 0.02 * total)).mean(1)
    # Callar a A y que nadie cante por mucho rato se siente vacío aunque la base suene. A calla mejor donde ella misma respira
    r -= w["mudo"] * np.maximum(0, x["mudo"][e, p["voz"]] - MUDO_S) / 8
    r += w["cierre"] * np.minimum(1, x["aire"][e] / 2)
    parte = ea / total
    r += w["juntas"] * np.minimum(1, (np.minimum(parte, 1 - parte) > 0.08).mean(1) / 0.6)
    # Batería y bajo solos: unos compases dan aire; muchos aburren
    desnuda = (ma + mb + vz_a + vz_b < 0.04 * total).sum(1)
    r -= w["desnuda"] * np.maximum(0, desnuda - 2) / 2
    # La base no se cae: nadie le pasa el ritmo a un tramo que casi no tiene batería
    pulso = ga * de_a + gb * de_b
    r -= w["pulso"] * (pulso < 0.12 * np.maximum(pulso.max(1, keepdims=True), d["golpe_a"][:2].mean())).mean(1)
    # Que nadie se vaya de golpe: perder más de la mitad de lo suyo en un compás se oye como un corte
    suya = np.concatenate([np.ones((len(parte), 1)), parte, np.zeros((len(parte), 1))], 1)
    r -= w["suelta"] * np.maximum(0, -np.diff(suya, axis=1) - 0.45).max(1) / 0.55
    r += w["prepara"] * vb[:, -2:].mean(1) * (d["melodia_b"][-2:].mean() > 0)
    # El relevo de la batería no espera al último compás: si todo llega junto con la voz y el hit de B, el cambio se siente seco
    r += w["relevo"] * ((p["base"] >= n / 2) & (p["base"] <= n - 2))
    # Y la melodía de A se va de a poco, no en un compás
    r -= w["seca"] * (p["baja"] < 2) * (d["melodia_a"][:4].mean() > 0.02 * d["golpe_a"][:4].mean())
    r += w["frase"] * np.mean([np.where(p[k] % 4 == 0, 1.0, 0.4) for k in ("base", "bajo", "sale", "entra")], 0)
    return r


def sortear_planes(puente: int, cuantos: int, azar, padres: list[dict], cierres: np.ndarray, voz_libre: bool) -> dict[str, np.ndarray]:
    """Planes al azar. La mitad son hijos de los votados buenos, con uno o dos cambios.

    `voz_libre`: la voz de A va bien con las notas de B. Si no, calla antes de perder su propio bajo.
    """
    par = lambda a, b: 2 * azar.integers(a // 2, b // 2 + 1, cuantos)
    p = {"base": par(2, puente), "percusion": azar.choice([0, 2, 4], cuantos), "sale": par(2, puente), "baja": azar.choice([1, 2, 4], cuantos),
         "entra": par(2, puente - 2), "sube": azar.choice([1, 2, 4], cuantos), "voz": par(2, puente),
         "vuelta_a": azar.integers(0, 2, cuantos), "vuelta_b": azar.integers(0, 2, cuantos)}
    p["bajo"] = np.where(azar.random(cuantos) < 0.6, p["base"], par(2, puente))
    p["calla"] = cierres[azar.integers(0, len(cierres), cuantos)] / 4
    if padres:
        for i in range(cuantos // 2):
            x = padres[int(azar.integers(len(padres)))]
            escala = puente / x["compases"]
            muta = set(azar.choice(CAMPOS, int(azar.integers(1, 3)), replace=False))
            for k in CAMPOS:
                if k == "calla" and k not in muta and k in x:      # los votos de antes no decían dónde callaba A
                    p[k][i] = x[k] * escala
                elif k != "calla" and k not in muta and k in x:
                    p[k][i] = 2 * round(x[k] * escala / 2) if k in ("base", "bajo", "sale", "entra", "voz") else x[k]
    p["base"], p["bajo"] = (np.clip(p[k], 2, puente) for k in ("base", "bajo"))
    p["sale"], p["entra"] = np.clip(p["sale"], 2, puente), np.clip(p["entra"], 2, puente - 2)   # primero respira la base de A
    p["baja"], p["sube"] = np.minimum(p["baja"], p["sale"]), np.minimum(p["sube"], puente - p["entra"])
    p["voz"] = np.maximum(p["voz"], p["entra"])       # nadie canta antes de que suene su música
    p["calla"] = cierres[callar(p["calla"], cierres, 4 * puente if voz_libre else 4 * p["bajo"])] / 4
    return p


def vector(p: dict, puente) -> np.ndarray:
    """El plan en números de 0 a 1, para saber cuánto se parecen dos."""
    return np.stack([np.asarray(p.get(k, 0), float) / (4 if k in ("percusion", "baja", "sube") else 1 if "vuelta" in k else puente) for k in CAMPOS], -1)


def parecido(u: np.ndarray, x: dict) -> np.ndarray:
    """De 0 a 1: cuánto se parece cada plan a uno votado. Los campos que ese voto no conocía no cuentan."""
    sabe = [k in x for k in CAMPOS]
    return 1 - np.abs(u - vector(x, x["compases"]))[:, sabe].mean(1)


def primer_b(p: dict):
    return np.minimum(np.minimum(p["entra"], p["base"] - p["percusion"]), p["bajo"])


def ultimo_a(p: dict):
    return np.maximum(np.maximum(p["sale"], p["base"] + p["percusion"]), p["bajo"])


def inventar(d: dict, razon: float, tope: float, azar, buenos: list[dict], malos: list[dict], guias: list[dict] = ()) -> tuple[dict, np.ndarray, float] | None:
    """El mejor plan para esta pareja, su camino de tempo y su puntaje. `guias`: planes de DJs, que pesan menos que los votados."""
    n, w = d["puente"], {k: x * float(azar.uniform(0.7, 1.4)) for k, x in PESOS.items()}   # cada fusión nace con gustos algo distintos
    padres = [buenos[i] for i in azar.permutation(len(buenos))[:4]]
    guias = [guias[i] for i in azar.permutation(len(guias))[:2]] if len(guias) else []
    p = sortear_planes(n, PLANES, azar, padres + guias, d["turnos"]["cierres"], d["armonia_voz"] >= VOZ_VA)
    entra, sale = np.maximum(0, primer_b(p)), np.minimum(n, ultimo_a(p))
    if d["sobre"]:
        sale = np.full(len(sale), n)
    r = notas(p, d, w)
    r = np.where(sale - entra >= min(4, n // 2), r, -np.inf)      # si no conviven, es un corte
    sale = np.maximum(sale, np.ceil(p["calla"]).astype(int))
    lejos = abs(np.log(razon))
    r -= w["prisa"] * np.maximum(0, lejos * 100 / np.maximum(1, sale - np.minimum(entra, 2)) - 1.5)
    u = vector(p, n)
    if padres:
        r += 0.8 * np.minimum(0.9, np.max([parecido(u, x) for x in padres], 0))
    if guias:
        r += 0.4 * np.minimum(0.9, np.max([parecido(u, x) for x in guias], 0))
    if malos:
        r -= 1.2 * np.maximum(0, np.max([parecido(u, x) for x in malos[-12:]], 0) - 0.8)
    for i in np.argsort(-r):
        if not np.isfinite(r[i]):
            return None
        ruta = camino(razon, n, int(entra[i]), int(sale[i]), tope)
        if ruta is not None:
            return {k: int(p[k][i]) for k in CAMPOS if k != "calla"} | {"calla": round(float(p["calla"][i]), 3), "compases": n}, ruta, float(r[i])
    return None


def contar(p: dict, sobre: bool) -> str:
    """El plan en palabras, en el orden en que pasa."""
    pasos = [(0, f"sigue la base de A{' en vuelta' if p['vuelta_a'] else ''}" + (" y su voz" if sobre else ""))]
    if not sobre and p["calla"]:
        pasos.append((min(int(p["calla"]), p["compases"] - 1), "la voz de A termina su frase"))
    if p["percusion"]:
        pasos.append((max(0, p["base"] - p["percusion"]), "se asoman los platillos de B"))
    pasos += [(p["entra"], "entra la melodía de B"), (p["sale"], "termina de irse la melodía de A"),
              *([(p["base"], "calla la base de A y queda la percusión aguda de B, ya a su tempo")] if p.get("cae", p["base"]) > p["base"] else []),
              (p.get("cae", p["base"]), "la batería de B toma el relevo" + (" en vuelta" if p["vuelta_b"] else "")), (p["bajo"], "el bajo de B toma el relevo"),
              (p["compases"], "B queda al frente")]
    return "; ".join(f"compás {c + 1}: {x}" for c, x in sorted(pasos, key=lambda y: y[0]))


# --- La técnica ---

def dos_tempos(ta: np.ndarray, tb: np.ndarray, k: int, kb: int, puente: int, relevo: int, inicio: float) -> tuple[np.ndarray, np.ndarray]:
    """Cada canción a su propio tempo: solo coinciden en el primer tiempo donde una base releva a la otra."""
    def desde(x, q):
        n = np.arange(q, q + 4 * puente + 1)
        medio = float(np.median(np.diff(x)))
        fuera = np.maximum(0, n - len(x) + 1) - np.maximum(0, -n)
        return x[np.clip(n, 0, len(x) - 1)] + fuera * medio
    ra, rb = desde(ta, k), desde(tb, kb - 4 * puente)
    ra = ra - ra[0] + inicio
    return ra, rb - rb[4 * relevo] + ra[4 * relevo]


def respiros(puente: int, eb: np.ndarray, antes: float, despues: float, mc: dict) -> list[tuple[int, int]]:
    """Dónde calla la base de A y dónde cae la de B en un relevo de tempos lejanos: (compás del relevo, compás de la caída).

    B cae al empezar una frase suya: al quedar al frente o 4 compases antes. En medio no hay bombo ni bajo, así que nadie oye dos
    tempos pelear. Solo valen los respiros que la melodía y la percusión aguda de B pueden llenar.
    """
    queda = 10 * np.log10(0.12 * eb[:, 0] + eb[:, 2] + 1e-9)     # sin contar su voz: puede que ahí no le toque cantar
    piso = min(antes, despues) - mc["respiro_baja_db"]
    salida = []
    for n in mc["respiro_compases"]:
        for cae in (puente, puente - 4):
            if cae - n >= max(3, puente // 2 - 1) and queda[cae - n: cae].min() >= piso:
                salida.append((cae - n, cae))
        if salida:
            break
    return salida


def _requisitos(a, b, m, largo: int, reglas: dict) -> dict:
    ua, k = a["unos"], a["frag"][:, None] + np.arange(0, largo + 1, 4)
    ub, q = b["unos"], b["frag"][:, None] - np.arange(0, largo + 1, 4)
    regular_a = (ua[np.minimum(k, len(ua) - 1)] | (k >= len(ua))).all(1)      # si A se acaba, su base sigue en vuelta
    regular_b = (ub[np.maximum(q, 0)] | (q < 0)).all(1)                       # y si B entra desde su inicio, también
    return {
        # Se encuentran a mitad de camino: cada una se estira como mucho lo que manda la regla
        "tempo demasiado distinto": np.abs(np.log1p(m.tempo)) <= 1.8 * np.log1p(reglas["tempo_max"]),
        "no hay beats suficientes": t.cabe(a, 16, 8)[:, None] & t.cabe(b, 0, 40)[None],
        "la cuenta del compás se rompe": regular_a[:, None] & (regular_b & t.compas_regular(b, 32))[None],
    }


def _ritmo(m) -> np.ndarray:
    """El tempo camina durante el puente: la diferencia molesta mucho menos que en las demás técnicas."""
    return m.ritmo + 0.4 * (np.exp(-((m.tempo / 0.12) ** 2)) - np.exp(-((m.tempo / 0.05) ** 2)))


def _render(tec, a, b, i, j, largo, m, cfg, sobre: bool = False, aparte: bool = False) -> t.Mezcla:
    """`sobre`: A sigue cantando durante el puente. `aparte`: tempos lejanos, los dos ritmos nunca suenan juntos."""
    mc, ha, hb, puente = cfg["motor"], a.huella, b.huella, largo // 4
    k, kb = int(ha["frag"][i]), int(hb["frag"][j])
    azar = np.random.default_rng(zlib.crc32(f"{a.id}{b.id}{i}-{j}-{largo}-{tec.nombre}-{mc.get('version', 0)}".encode()))
    igual, armonia = t.igualar(a, b), float((m.armonia_voz if sobre else m.armonia)[i, j])
    db_igual, regla = 20 * np.log10(igual), cfg["reglas"]["tempo_max"]

    # Lo que hay para armar: cada instrumento en vivo o en vuelta
    vivos_a, vivos_b = [k + 4 * c for c in range(puente + COLA)], [kb - largo + 4 * c for c in range(puente)]
    va = mejor_vuelta(ha, max(0, k - 32), k) or (k - 8, 2)
    vb = mejor_vuelta(hb, kb, min(kb + 32, len(hb["tiempos"]) - 1)) or (kb, 2)
    vuelta_a = [va[0] + 4 * (c % va[1]) for c in range(puente + COLA)]
    # La vuelta de B termina justo cuando B queda al frente: así el último compás empalma con el primero
    vuelta_b = [vb[0] + 4 * ((c - puente) % vb[1]) for c in range(puente)]
    pot = lambda h, compases, extra=0.0: np.concatenate([energia_capas(h, q, 4, extra) for q in compases])
    ea, eb = pot(ha, vivos_a[:puente]), pot(hb, vivos_b, db_igual)
    ga, gb = pot(ha, vuelta_a[:puente])[:, 0], pot(hb, vuelta_b, db_igual)[:, 0]
    fuerte_a = energia_capas(ha, k - 16, 16)
    # La melodía y el bajo comparten acordes: van siempre juntos. Si A se apaga al terminar su hit, los últimos 4 compases se repiten
    repite_a = ea[: max(2, puente // 2), 1:3].sum(1).mean() < 0.25 * fuerte_a[:, 1:3].sum(1).mean() and k >= 16
    acordes_a = [k - 16 + 4 * (c % 4) for c in range(puente + COLA)] if repite_a else vivos_a
    if repite_a:
        ea[:, 1:3] = pot(ha, acordes_a[:puente])[:, 1:3]
    fuerte_b = energia_capas(hb, kb, 16, db_igual)
    repite_b = vivos_b[0] < 0 or eb[puente // 2:, 1:3].sum(1).mean() < 0.1 * fuerte_b[:, 1:3].sum(1).mean()
    # Sin nada antes de su entrada, B presta los acordes de sus primeros compases
    acordes_b = [kb + 4 * ((c - puente) % 4) for c in range(puente)] if repite_b else vivos_b
    if repite_b:
        eb[:, 1:3] = pot(hb, acordes_b, db_igual)[:, 1:3]
    compas = lambda q: np.array([ha["voz_beat"][max(0, x): max(0, x) + 4].mean() if x + 4 < len(ha["voz_beat"]) else 0.0 for x in q])
    # A sigue cantando hasta terminar una frase. Con sus acordes en vuelta solo termina la que ya empezó
    voz_a_va = float(m.armonia_voz[i, j]) if sobre or m.semitonos[i, j] == 0 else 0.0
    if sobre:
        canta_b = np.array([hb["voz_beat"][x: x + 4].mean() if x >= 0 else 0.0 for x in vivos_b])
        canta_a = np.minimum(1, 1.5 * compas(vivos_a[:puente]))
        voces = {"cierres": np.array([4.0 * puente]), "canta_a": canta_a[None], "mudo": np.zeros((1, puente + 1)), "aire": np.zeros(1),
                 "canta_b": np.array([[(np.arange(puente) >= x) * canta_b * (1 - canta_a) for x in range(puente + 1)]])}
    else:
        cierres = cierres_de(ha, k, 4 * puente - 1, oidas=aparte)
        voces = turnos(ha, hb, k, kb, puente, cierres[:1] if repite_a else cierres, repite_b)
    suma = lambda x: 10 * np.log10(float(x.sum(1).mean()) + 1e-9)
    antes, despues = suma(fuerte_a), suma(fuerte_b)
    datos = {"puente": puente, "sobre": sobre, "armonia": armonia, "golpe_a": ea[:, 0], "golpe_b": eb[:, 0], "golpe_a_vuelta": ga, "golpe_b_vuelta": gb,
             "bajo_a": ea[:, 1], "bajo_b": eb[:, 1], "melodia_a": ea[:, 2], "melodia_b": eb[:, 2], "voz_a": ea[:, 3], "voz_b": eb[:, 3],
             "turnos": voces, "armonia_voz": voz_a_va, "antes": antes, "despues": despues, "meta": np.linspace(antes, despues, puente + 2)[1:-1]}
    beats_a, beats_b = golpes(a, cfg), golpes(b, cfg)
    paso = lambda x, q: float(np.mean(np.diff(x[max(0, q - 8): q + 9])))
    razon = paso(beats_b, kb) / paso(beats_a, k)
    buenos, malos = aprender.planes(cfg, sobre)
    elegido = None if aparte else inventar(datos, razon, regla, azar, buenos, malos, maestros.guias(cfg, sobre, a.genero, b.genero))
    if aparte:
        # A canta hasta donde llega su base; de los relevos posibles, el que menos rato deja sin cantante
        # Si B puede sostenerlo, entre una base y la otra hay un respiro sin bombo ni bajo; si no, una releva a la otra en el mismo golpe
        caidas = dict(respiros(puente, eb, antes, despues, mc))
        relevos = list(caidas) or [puente // 2, puente // 2 + 1, puente // 2 + 2]
        prueba = {r: int(callar(r, voces["cierres"], 4 * r)[0]) for r in azar.permutation(relevos)}
        # y entre los que quedan parejos, donde A canta más: que no se sienta que se fue antes de tiempo
        r = int(min(prueba, key=lambda r: max(MUDO_S, voces["mudo"][prueba[r], r + 1]) - min(2, voces["aire"][prueba[r]]) - 0.25 * voces["cierres"][prueba[r]]))
        cae = caidas.get(r, r)
        # Con notas que chocan, las melodías solo se cruzan un compás
        cruce = dict(sale=r + 2, baja=4, entra=r - 2, sube=4) if armonia >= VOZ_VA else dict(sale=r + 1, baja=1, entra=r, sube=1)
        elegido = dict(base=r, cae=cae, calla=round(float(voces["cierres"][prueba[r]]) / 4, 3), percusion=0, bajo=cae, **cruce, voz=r + 1, vuelta_a=int(ga.mean() > 1.5 * ea[:r, 0].mean()),
                       vuelta_b=int(gb.mean() > 1.5 * eb[r:, 0].mean()), compases=puente), np.ones(puente + 1), 0.0    # cada una va a su tempo: B ya está en el suyo cuando queda sola
    elif elegido is None:     # `viable` ya lo descartó salvo casos límite: mitad y mitad siempre existe
        medio = 2 * (puente // 4)
        plan = dict(base=medio, percusion=0, bajo=medio, sale=min(puente, medio + 2), baja=2, entra=max(0, medio - 2), sube=2, voz=medio, calla=round(float(voces["cierres"][0]) / 4, 3), vuelta_a=0, vuelta_b=0, compases=puente)
        elegido = plan, camino(razon, puente, plan["entra"], puente if sobre else plan["sale"], regla), 0.0
    plan, ruta, nota = elegido
    ruta = np.linspace(0, 1, puente + 1) if ruta is None else ruta

    # La rejilla del puente
    previo = max(0, k - mc["antes_beats"])
    origen, atras = t.muestras_beats(ha)[previo], min(POSTERIOR, k - previo) // 4 * 4
    rejilla, final = hacer_rejilla(beats_a, beats_b, k, kb, puente, ruta, mc["despues_beats"] + 2, float(beats_a[k] - origen))
    # Corrección: si la medida encontró a B corrida respecto a A, todo B se mueve con sus relevos
    corre, rejilla_b = float(mc.get("correr", 0.0)), rejilla
    if aparte:
        rejilla, rejilla_b = dos_tempos(beats_a, beats_b, k, kb, puente, plan["base"], float(rejilla[0]))
        final = final - final[0] + rejilla_b[-1]
    paso_b = float(np.mean(np.diff(final[:17])))
    rejilla_b, final_b = rejilla_b + corre, final + corre
    marcas, ini = np.round(rejilla_b[::4]).astype(int), int(round(rejilla[0]))
    if aparte:    # antes del relevo mandan los compases de A
        marcas[: plan["base"]] = np.round(rejilla[: 4 * plan["base"]: 4])
    marcas[0] = ini
    ent = int(marcas[-1])
    total = ent + int(mc["despues_beats"] * paso_b)

    # Las pistas de cada una, sin automatizar
    pre = [k - atras + 4 * c for c in range(atras // 4)]
    extra = rejilla[-1] + np.arange(1, 4 * COLA + 1) * float(np.mean(np.diff(rejilla[-9:])))
    rej_a = np.concatenate([beats_a[k - atras: k] - origen, rejilla, extra])
    golpes_a, golpes_b = (vuelta_a if plan["vuelta_a"] else vivos_a), (vuelta_b if plan["vuelta_b"] else vivos_b)
    cruda = montar(a, {(0, 1): pre + golpes_a, (1, 3): pre + acordes_a, (3, 4): pre + vivos_a}, rej_a, total, cfg, corte=atras)
    limpio = max(0, ini - 420)     # antes del puente A queda intacta, muestra por muestra
    cruda[:, :limpio] = t.tramo_a(a, origen, limpio)
    sigue = [kb + 4 * c for c in range((mc["despues_beats"] + 2) // 4)]
    rej_b = np.concatenate([rejilla_b, final_b[1: 4 * len(sigue) + 1]])
    crudb = montar(b, {(0, 1): golpes_b + sigue, (1, 3): acordes_b + sigue, (3, 4): vivos_b + sigue}, rej_b, total, cfg) * igual
    ya, yb = cruda.copy(), crudb.copy()

    # Voces: frases completas, nunca dos a la vez
    en_salida = lambda s: float(np.interp(np.interp(s * t.FS, beats_a, np.arange(len(beats_a))) - k, np.arange(-atras, len(rej_a) - atras), rej_a))
    aqui = ha["tiempos"][k + (largo if sobre else 0)] if k + largo < len(ha["tiempos"]) or not sobre else ha["duracion"]
    termina = 0.0 if sobre else 4 * plan["calla"]
    calla_a = ent if sobre else int(np.interp(termina, np.arange(len(rejilla)), rejilla) + 0.05 * t.FS) if termina else ini
    if not termina:
        for p, q in ha["frases"]:            # una frase que apenas arranca no llega a sonar
            if p + 0.06 < aqui < q - 0.06 and (aqui - p) * ha["bpm"] / 60 <= mc["arranque_beats"] + 0.1:
                ya[t.VOZ] *= t.cambio(total, int(en_salida(p)), False, int(0.03 * t.FS))
    canta = 0.0
    if sobre:
        sale, entra, canta = t.relevo(a, b, ya[t.VOZ], crudb[t.VOZ], int(marcas[max(0, puente - 4)]), ent, paso_b, cfg)
    else:
        sale = t.cambio(total, calla_a, False, int(0.04 * t.FS) if termina else int(0.008 * t.FS))
        desde_b = max(int(marcas[min(plan["voz"], puente)]), calla_a - int(0.03 * t.FS))
        if repite_b:                         # sus acordes están en vuelta: la voz de antes no va con ellos. Solo vale una frase que arranque al final
            desde_b = max(desde_b, ent - int(2 * paso_b))
        entra = t.voz_en_huecos(a, b, ya[t.VOZ] * sale, crudb[t.VOZ], desde_b, ent, paso_b, cfg)
    ya[t.VOZ] *= sale
    yb[t.VOZ] *= entra
    canta_en = int(np.argmax(entra[:, 0] > 0.5)) if entra.max() > 0.5 else ent
    canta = canta or max(0.0, (ent - canta_en) / paso_b)

    # Relevo de instrumentos
    sortea = lambda opciones, clave, inicial: aprender.sortear(opciones, clave, inicial, buenos, malos, azar)
    filtro, remate, con_eco = sortea(FILTROS, "filtro", (0.6, 0.4)), sortea(REMATES, "remate", (0.5, 0.25, 0.25)), sortea(ECOS, "eco", (0.6, 0.4))
    base, bajo, perc = int(marcas[plan["base"]]), int(marcas[plan["bajo"]]), plan["percusion"]
    lugar = lambda c: int(marcas[int(np.clip(c, 0, puente))])
    # `cae`: donde entra el bombo de B. Solo en el relevo de bases puede ser después de que calle la base de A
    compas_cae = plan.get("cae", plan["base"])
    cae = int(marcas[compas_cae])
    tiene_a, tiene_b = t.cambio(total, base, False), t.cambio(total, cae, True)
    cede, asoma = np.zeros((total, 1), np.float32), np.zeros((total, 1), np.float32)
    if perc:
        # Solo platillos y percusión aguda: los dos bombos nunca suenan juntos
        fin_a = max(lugar(plan["base"] + perc), base + 1)
        cede = tiene_b * t.curva(total, [(base, 0.55), (fin_a, 0.0)])
        asoma = tiene_a * t.curva(total, [(lugar(plan["base"] - perc), 0.0), (base, 0.6)])
    elif cae > base:
        asoma = t.cambio(total, base, True) * t.cambio(total, cae, False)     # la percusión aguda de B enseña el tempo nuevo antes de que caiga el bombo
    ya[t.BATERIA] = ya[t.BATERIA] * tiene_a + _agudos(ya[t.BATERIA], cede)
    yb[t.BATERIA] = yb[t.BATERIA] * tiene_b + _agudos(yb[t.BATERIA], asoma)
    aire = sortea(AIRES, "aire", (0.35, 0.25, 0.4))
    yb[t.BAJO] *= t.cambio(total, bajo, True, int(0.02 * t.FS))
    fin_mel, ini_mel = lugar(plan["sale"]), lugar(plan["entra"])
    empieza_a_irse = lugar(plan["sale"] - plan["baja"])
    ya[t.MELODIA] = barrido(ya[t.MELODIA], empieza_a_irse, fin_mel, filtro, fin_mel) * t.curva(total, [(empieza_a_irse, 1.0), (max(fin_mel, empieza_a_irse + 1), 0.0)])
    sube = t.curva(total, [(ini_mel, 0.0), (max(lugar(plan["entra"] + plan["sube"]), ini_mel + 1), 1.0)])
    limpia = t.cambio(total, bajo, True, int(paso_b))
    yb[t.MELODIA] = t.ceder_graves(yb[t.MELODIA], limpia, 1 - limpia, ini_mel, bajo, 160) * sube
    # Como los DJs: el bajo de A suelta un momento antes y el de B se siente al caer. Nunca antes de que empiece el puente, ni si debajo no queda nada
    suelta = max(ini, bajo - int({"no": 0, "medio": 2, "compas": 4}[aire] * paso_b))
    if cae > base:
        aire, suelta = "no", base        # el bajo de A se va con su batería
    elif suelta < bajo and not _se_sostiene(ya, yb, suelta, bajo, int(8 * paso_b), cfg["reglas"]):
        aire, suelta = "no", bajo
    ya[t.BAJO] *= t.cambio(total, suelta, False, int(0.02 * t.FS))
    # El aviso va justo antes de que caiga la base de B: al quedar al frente o, en un relevo de bases, donde de verdad entra
    llega = compas_cae if aparte else puente
    ultimo, golpe = int(marcas[llega - 1]), int(marcas[llega])
    if remate == "redoble":
        redoble((ya if plan["base"] > llega - 1 else yb)[t.BATERIA], ultimo, (golpe - ultimo) / 4)
    elif remate == "subida":
        n = min(golpe - ini, int(8 * paso_b))
        fuerza = float(np.sqrt(((ya + yb)[:, max(0, golpe - n): golpe].sum(0) ** 2).mean()))
        yb[t.MELODIA, golpe - n: golpe] += piezas.subida(n, 0.2 * fuerza, azar)
    libre = min(4, int((canta_en - calla_a) / paso_b), pausa_de(a, cruda[t.VOZ], calla_a, paso_b, cfg)) if con_eco == "si" and not sobre and calla_a > ini else 0
    if libre >= 2:
        piezas.eco(ya[t.VOZ], calla_a, paso_b, libre)
    else:
        con_eco = "no"
    if sobre and mc.get("eco_salida"):
        con_eco = despedir(a, b, cruda, ya, yb, ini, ent, paso_b, cfg)
    if cae > base:      # el refuerzo se calcula con la base de A que se fue antes del respiro
        cuerpo_a = np.concatenate([np.zeros((4, cae - base, 2), np.float32), cruda[:, : total - cae + base]], 1)
    db = t.dar_cuerpo(yb, cuerpo_a if cae > base else cruda, cae, paso_b, cfg)
    fader = t.nivelar(ya, yb, marcas, puente, cfg["reglas"]["salto_db"])
    ya *= fader
    yb *= fader

    # Cuánto se estiró cada una mientras se oía
    suena_a = 4 * (puente if sobre else min(puente, max(ultimo_a(plan), int(np.ceil(plan["calla"])))))
    suena_b = 4 * max(0, min(primer_b(plan), plan["voz"]))
    propio = lambda beats, inicio, n: beats[inicio: inicio + n + 1]
    estira = lambda orig, dest: cambio_real(orig, dest[: len(orig)]) if len(orig) > 8 else 0.0
    estirado = max(estira(propio(beats_a, k, min(suena_a, len(beats_a) - 1 - k)), rejilla),
                   estira(propio(beats_b, max(0, kb - largo + suena_b), 4 * puente - max(suena_b, largo - kb)), rejilla_b[max(suena_b, largo - kb):]))
    # Donde se miden juntas: desde que asoma B hasta que se va A, y al menos 4 compases alrededor del relevo
    d1, d2 = min(suena_b // 4, max(0, plan["base"] - 2)), max(suena_a // 4, min(puente, plan["base"] + 2))
    fin_a = int(marcas[min(puente, suena_a // 4)])
    colocada = t.Entrada(crudb, int(marcas[suena_b // 4]), largo - suena_b, final_b, beats_b[kb: kb + len(final_b)], canta)
    cambio_bpm = (1 / razon - 1) * 100
    cae_txt = f"{compas_cae - plan['base']} compases" if compas_cae - plan["base"] > 1 else "un compás"
    extras = [f"tempos muy distintos ({abs(cambio_bpm):.0f} %): los dos ritmos no suenan juntos, solo se cruzan las melodías" + (f"; {cae_txt} sin bombo ni bajo antes de que caiga B" if cae > base else "")] if aparte else [f"el tempo {'sube' if cambio_bpm > 0 else 'baja'} {abs(cambio_bpm):.0f} % poco a poco durante el puente"] if abs(cambio_bpm) >= 1 else []
    extras += [x for x in ("la melodía de A se va con un filtro" if filtro == "sube" else "", {"redoble": "redoble antes de B", "subida": "una subida anuncia a B"}.get(remate, ""),
                           "eco en la última palabra de A" if con_eco == "si" else "",
                           "" if aire == "no" else f"el bajo de A suelta {'medio compás' if aire == 'medio' else 'un compás'} antes de que entre el de B", f"B corrida {corre / t.FS * 1000:+.0f} ms para calzar los golpes" if corre else "",
                           "las dos siguen su batería golpe a golpe" if mc.get("pegado") else "") if x]
    saltos = {int(round(rejilla[4 * c])) for c in range(1, puente) for x in (golpes_a, acordes_a) if x[c] != x[c - 1] + 4}
    saltos |= {int(marcas[c]) for c in range(1, puente) for x in (golpes_b, acordes_b) if x[c] != x[c - 1] + 4}
    return t.Mezcla(
        a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=crudb[:3].sum(0), a_voz=cruda[3], b_voz=crudb[3], a_golpes=cruda[0], b_golpes=crudb[0], inicio=ini, entrada=ent, fin=ent, beat=paso_b,
        colocada=colocada, estirado=estirado, juntas=None if aparte else (int(marcas[d1]), int(marcas[min(puente, max(d2, d1 + 2))])), ritmo_en=base if aparte else None, uniones=sorted({ini, base, cae, bajo, suelta, ent, fin_a, calla_a} | saltos),
        notas=[f"Plan de {puente} compases: " + contar(plan, sobre), *extras, *([f"La voz de B canta {canta:.0f} beats antes de quedar al frente"] if canta >= 1 else []), *t.nota_cuerpo(db)],
        receta={"plan": plan, "sobre": sobre, "filtro": filtro, "remate": remate, "eco": con_eco, "aire": aire, "nota": round(nota, 3)})


def pausa_de(a, cruda: np.ndarray, desde: int, beat: float, cfg: dict) -> int:
    """Beats enteros, hasta 4, sin que A empiece otra frase en su grabación. Un eco encima de esa frase, ya callada, parecería una frase cortada."""
    if a.huella["voz_umbral"] >= 0:
        return 4
    margen = int(0.25 * beat)      # la cola de la última palabra no es otra frase
    canta = np.flatnonzero(v.limpiar(v.nivel_db(cruda[desde + margen: desde + int(5 * beat)], t.FS) > a.huella["voz_umbral"], cfg["huella"]))
    return min(4, int((margen + canta[0] * v.CUADRO_S * t.FS) / beat)) if len(canta) else 4


def despedir(a, b, cruda: np.ndarray, ya: np.ndarray, yb: np.ndarray, ini: int, ent: int, beat: float, cfg: dict) -> str:
    """La última palabra de A se repite y se apaga, si hay lugar antes de que cante B. Devuelve "si" o "no". Cambia `ya` en su lugar."""
    if a.huella["voz_umbral"] >= 0:
        return "no"
    borde, tope = int(8 * beat), min(ya.shape[1], ent + int(4 * beat))
    suena = v.limpiar(v.nivel_db(ya[t.VOZ, ini - borde if ini > borde else 0: tope], t.FS) > a.huella["voz_umbral"], cfg["huella"])
    frases = v.frases(suena, cfg["huella"]) * t.FS + max(0, ini - borde)
    frases = frases[frases[:, 1] > ini + 4 * beat] if len(frases) else frases
    if not len(frases):
        return "no"
    calla = min(int(frases[-1, 1]), ent)
    canta = np.zeros(0)
    if b.huella["voz_umbral"] < 0:
        canta = np.flatnonzero(v.limpiar(v.nivel_db(yb[t.VOZ, calla: calla + int(6 * beat)], t.FS) > b.huella["voz_umbral"] + 20 * np.log10(t.igualar(a, b)), cfg["huella"]))
    libres = min(int(min(canta[0] * v.CUADRO_S * t.FS if len(canta) else np.inf, tope - calla) / beat), pausa_de(a, cruda[t.VOZ], calla, beat, cfg))
    if libres < 2:
        return "no"
    piezas.eco(ya[t.VOZ], calla, beat, libres)
    return "si"


def _se_sostiene(ya: np.ndarray, yb: np.ndarray, desde: int, hasta: int, antes: int, reglas: dict) -> bool:
    """Si sin el bajo de A, entre `desde` y `hasta`, lo demás sigue llenando. Más estricto que la regla del hueco: 6 dB y la mitad del tiempo."""
    from dj_auto.analisis.volumen import ponderar

    p, n = max(0, desde - antes), t.FS // 20
    todo = ya[:, p:hasta].sum(0) + yb[:, p:hasta].sum(0)
    db = lambda x: 10 * np.log10((ponderar(x, t.FS) ** 2)[: len(x) // n * n].sum(1).reshape(-1, n).mean(1) + 1e-12)
    normal, resto = np.median(db(todo)), db(todo - ya[t.BAJO, p:hasta])[(desde - p) // n:]
    huecos = v.tramos(resto < normal - (reglas["hueco_db"] - 6))
    return not len(huecos) or float((huecos[:, 1] - huecos[:, 0]).max()) * n / t.FS <= reglas["hueco_s"] / 2


def _agudos(x: np.ndarray, g: np.ndarray) -> np.ndarray:
    """Solo los platillos y la percusión aguda de `x`, donde `g` los deja sonar."""
    y, toca = np.zeros_like(x), np.flatnonzero(g[:, 0] > 0)
    if len(toca):
        p, q, borde = int(toca[0]), int(toca[-1]) + 1, t.FS // 2
        i = max(0, p - borde)
        y[p:q] = t.sin_graves(x[i: q + borde], 500)[p - i: q - i] * g[p:q]
    return y


def _viable(a, b, i, j, largo, cfg) -> bool:
    """¿Hay forma de que ninguna se estire de más mientras se oye?"""
    paso = lambda h, q: float(np.mean(np.diff(h["tiempos"][max(0, q - 8): q + 9])))
    razon = paso(b.huella, int(b.huella["frag"][j])) / paso(a.huella, int(a.huella["frag"][i]))
    return abs(np.log(razon)) <= 1.85 * np.log1p(cfg["reglas"]["tempo_max"])


class Fusion(t.Tecnica):
    nombre = "fusión por pistas"
    descripcion = "A termina su hit, su base sigue y los instrumentos de B toman el relevo uno por uno"
    largos = (32, 48, 64)
    mezcla_larga = corregible = funde = True

    def requisitos(self, a, b, m, largo, reglas):
        return _requisitos(a, b, m, largo, reglas) | {
            "la frase de A no cabe en el puente": (t.salida_posible(a) | (falta_frase(a) <= 8))[:, None]}

    def factores(self, a, b, m, largo):
        return {"ritmo": _ritmo(m), "armonia": 0.25 + 0.75 * m.armonia, "frase": m.frase, "energia": m.energia,   # si las notas chocan, no se cruzan
                "voz": voz_seguida(a, b, largo, 0.7)}

    def viable(self, a, b, i, j, largo, cfg):
        return _viable(a, b, i, j, largo, cfg)

    def render(self, a, b, i, j, largo, m, cfg):
        return _render(self, a, b, i, j, largo, m, cfg)


class VozFusion(t.Tecnica):
    nombre = "fusión con la voz de A"
    descripcion = "A canta su hit mientras sus instrumentos se cambian por los de B; al terminar, canta B"
    largos = (32, 48)
    mezcla_larga = corregible = funde = True

    def cruce(self, largo):
        return largo, 0

    def suelta_a(self, largo):
        return 0, largo

    def requisitos(self, a, b, m, largo, reglas):
        return _requisitos(a, b, m, largo, reglas) | {
            "A casi no canta en ese tramo": (t.voz_media(a, 0, largo) >= 0.45)[:, None],
            "la voz de A se cortaría al salir": t.salida_posible(a, largo)[:, None] & t.cabe(a, 16, largo + 8)[:, None],
            # Su voz va sobre los acordes de B: las notas tienen que llevarse, y sin cambiarle el tono
            "la voz de A no va con las notas de B": (m.armonia_voz >= VOZ_VA) & (m.semitonos == 0),
        }

    def factores(self, a, b, m, largo):
        entrada = np.where(t.salida_limpia(b), 1.0, 0.5)[None]
        return {"ritmo": _ritmo(m), "armonia": m.armonia_voz, "frase": m.frase, "energia": m.energia,
                "voz": 0.5 * np.minimum(1, t.voz_media(a, 0, largo) + 0.2)[:, None] + 0.5 * entrada}

    def viable(self, a, b, i, j, largo, cfg):
        return _viable(a, b, i, j, largo, cfg)

    def render(self, a, b, i, j, largo, m, cfg):
        return _render(self, a, b, i, j, largo, m, cfg, sobre=True)


class Relevo(t.Tecnica):
    nombre = "relevo de bases"
    descripcion = "Tempos muy distintos: la base de A le pasa el turno a la de B mientras sus melodías se cruzan"
    largos = (32, 48)
    funde = True

    def requisitos(self, a, b, m, largo, reglas):
        r = _requisitos(a, b, m, largo, reglas)
        # Con tempos cercanos hay formas mejores. En un rescate vale siempre: la canción que suena no tiene un pulso claro
        lejos = np.abs(np.log1p(m.tempo)) > 1.8 * np.log1p(reglas["tempo_max"])
        return {k: x for k, x in r.items() if "tempo" not in k} | {
            "el tempo es parecido: hay formas mejores": lejos | bool(reglas.get("rescate")),
            "la frase de A no cabe en el puente": (t.salida_posible(a) | (falta_frase(a) <= 8))[:, None]}

    def factores(self, a, b, m, largo):
        return {"ritmo": np.full(m.ritmo.shape, 0.4), "armonia": m.armonia, "frase": m.frase, "energia": m.energia, "voz": voz_seguida(a, b, largo, 0.6)}

    def render(self, a, b, i, j, largo, m, cfg):
        return _render(self, a, b, i, j, largo, m, cfg, aparte=True)
