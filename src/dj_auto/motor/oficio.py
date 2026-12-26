"""Qué tan parecido suena un cambio a los que hacen los DJs.

De cada cambio de `mezclas_dj/` se miden 24 cosas que se oyen: cuánto baja la fuerza, si la batería cambia de nivel, si el bajo suelta
antes de que entre el otro, cuánto se mueve el pulso, qué pasa con las notas, los agudos y la voz. Con eso se sabe qué es normal en un
DJ y cuánto. Una mezcla del programa se mide igual, y su nota es la parte de los cambios de DJ que son más raros que ella.

No usa los votos: solo las mezclas de DJs que la persona dejó en esta PC. Sin ellas no opina.
"""

from __future__ import annotations

import numpy as np

from dj_auto.analisis import mezcla_ciega, mezcla_dj as md
from dj_auto.analisis.capas import FS
from dj_auto.analisis.mezcla_dj import BAJO, BATERIA, MELODIA, VOZ

CERCA = 36          # beats que se miran a cada lado
PREVIAS = ("salto_todo", "energia_sube", "cambia_bateria", "cambia_bajo", "cambia_melodia", "tempo", "notas_igual")   # se saben antes de armar el audio
TOPE = 4.0          # una sola medida rarísima no decide por las demás
_cache: dict[str, tuple] = {}


# --- Escuchar ---

def golpes(bateria: np.ndarray, bordes: np.ndarray) -> np.ndarray:
    """Cuánto sube la batería en cada cuarto de beat (beats, 4)."""
    n = FS // 200
    fuerza = np.sqrt((bateria[: len(bateria) // n * n].mean(1).reshape(-1, n) ** 2).mean(1))
    sube = np.maximum(0, np.diff(fuerza, prepend=fuerza[:1]))
    cuartos = np.append(np.concatenate([np.linspace(a, b, 5)[:4] for a, b in zip(bordes[:-1], bordes[1:])]), bordes[-1])
    q = np.maximum(0, np.clip((cuartos * 200).astype(int), 0, len(sube)) - 4)      # 20 ms antes: así no se parte el golpe
    return np.array([sube[a: max(a + 1, b)].max() if a < len(sube) else 0.0 for a, b in zip(q[:-1], q[1:])]).reshape(-1, 4)


def escuchar(capas: np.ndarray, tiempos: np.ndarray) -> dict[str, np.ndarray]:
    """Los datos de cada beat que usa `medidas`. `capas`: (4, muestras, 2). `tiempos`: segundos de cada beat."""
    bordes = np.append(tiempos, tiempos[-1] + np.median(np.diff(tiempos[-9:])))
    return {"tiempos": np.asarray(tiempos, float), "bandas": np.stack([md.bandas(c, bordes) for c in capas], 1),
            "notas": mezcla_ciega.notas(capas, bordes), "golpes": golpes(capas[BATERIA], bordes)}


# --- Medir ---

_db = lambda p: 10 * np.log10(p + 1e-9)


def _suave(x: np.ndarray, n: int = 4) -> np.ndarray:
    return np.convolve(np.pad(x, (n // 2, n - 1 - n // 2), "edge"), np.ones(n) / n, "valid")


def _racha(q: np.ndarray) -> int:
    """Lo más que dura seguido."""
    borde = np.flatnonzero(np.diff(np.r_[False, q, False].astype(int)))
    return int((borde[1::2] - borde[::2]).max(initial=0))


def _forma(x: np.ndarray) -> np.ndarray:
    y = x - x.mean(-1, keepdims=True)
    return y / (np.linalg.norm(y, axis=-1, keepdims=True) + 1e-9)


def medidas(x: dict[str, np.ndarray], desde: float, hasta: float) -> dict[str, float] | None:
    """Lo que se oye en el cambio que va de `desde` a `hasta` segundos. None si no hay bastante música a los lados."""
    t, n = x["tiempos"], len(x["tiempos"])
    i0 = int(np.searchsorted(t, desde - 0.1))
    i1 = max(i0 + 1, int(np.searchsorted(t, hasta - 0.1)))
    antes, luego = slice(max(0, i0 - CERCA), max(1, i0 - 2)), slice(min(n - 2, i1 + 2), min(n, i1 + CERCA))
    if antes.stop - antes.start < 16 or luego.stop - luego.start < 16 or luego.stop > n - 4 and n - 4 - luego.start < 11:
        return None
    puente, junto, cerca = slice(max(0, i0 - 4), min(n, i1 + 8)), slice(max(0, i0 - 16), min(n, i1 + 16)), slice(max(0, i0 - 8), i1 + 8)
    b, r = x["bandas"].astype(float), {}
    bandas = b.reshape(n, 4, 2, -1).mean(2)
    todo, capa = _db(b.sum((1, 2))), _db(b.sum(2))
    menor = lambda y: min(np.median(y[antes]), np.median(y[luego]))
    cambia = lambda y: float(np.median(y[luego]) - np.median(y[antes]))
    baja = lambda y: float(y[puente].min() - menor(y))

    # Fuerza: la de todo y la de cada instrumento
    r["baja_todo"], r["salto_todo"], r["energia_sube"] = baja(_suave(todo)), abs(cambia(todo)), cambia(todo)
    for k, nombre in ((BATERIA, "bateria"), (BAJO, "bajo"), (MELODIA, "melodia")):
        y = _suave(capa[:, k])
        r["baja_" + nombre], r["cambia_" + nombre] = max(-25.0, baja(y)), abs(cambia(y))
    calla = lambda k: capa[junto, k] < np.percentile(capa[:, k], 80) - 14
    r |= {"sin_bateria": _racha(calla(BATERIA)), "sin_bajo": _racha(calla(BAJO)), "sin_voz": _racha(calla(VOZ))}
    r["opaco"] = baja(_suave(_db(bandas[:, :, 38:].sum((1, 2)) * 2)))

    # Golpe: cada compás contra el anterior, y el dibujo de antes contra el de después
    g = x["golpes"] / (np.sqrt((x["golpes"] ** 2).mean()) + 1e-9)
    compas = _forma(np.stack([g[j: j + 4].ravel() for j in range(n - 4)]))
    sigue = (compas[:-4] * compas[4:]).sum(1)[max(0, i0 - 6): i1 + 6]
    r["golpe_minimo"] = float(sigue.min()) if len(sigue) else 0.0
    dibujo = lambda y: np.stack([y[k::4].mean(0) for k in range(4)])
    a, d = dibujo(compas[antes.start: antes.stop - 3]), dibujo(compas[luego.start: min(luego.stop, n - 4)])
    igual = (a @ d.T) / (np.linalg.norm(a, axis=1)[:, None] * np.linalg.norm(d, axis=1)[None] + 1e-9)
    r["golpe_igual"] = float(max(np.mean([igual[i, (i + s) % 4] for i in range(4)]) for s in range(4)))

    # Pulso
    paso = np.diff(t)
    lejos = abs(np.log2(np.median(paso[antes]) / np.median(paso[luego.start: min(luego.stop, n - 1)])))
    r["tempo"] = float(2 ** min(lejos, abs(lejos - 1)) - 1)
    r["pulso"] = float(np.percentile(np.abs(paso[cerca] / np.median(paso[cerca]) - 1), 90))

    # Notas
    notas = x["notas"].astype(float)
    na, nd = _forma(notas[antes].mean(0)), _forma(notas[luego].mean(0))
    cada = _forma(np.stack([notas[max(0, j - 2): j + 2].mean(0) for j in range(n)]))[puente]
    r["notas_igual"], r["notas_puente"] = float(na @ nd), float(np.maximum(cada @ na, cada @ nd).mean())

    # Lo brusco: cuánto cambia todo entre un compás y el siguiente, contra lo normal en esas canciones
    dibujos = np.maximum(_db(bandas), -60).reshape(n, -1)
    suma = np.vstack([np.zeros((1, dibujos.shape[1])), np.cumsum(dibujos, 0)])
    medio = (suma[4:] - suma[:-4]) / 4
    salto = np.sqrt(((medio[4:-1] - medio[:-5]) ** 2).mean(1))
    normal = np.median(salto) + 1e-9
    tramo = salto[max(0, i0 - 8): i1 + 4]
    r["brusco"], r["movido"] = (float(f(tramo) / normal) if len(tramo) else 1.0 for f in (np.max, np.mean))
    r["distinto"] = float(np.sqrt(((dibujos[antes].mean(0) - dibujos[luego].mean(0)) ** 2).mean()) / normal)

    # Voz, y cuánto tarda en volver el bajo
    r["voz_puente"] = float((capa[junto, VOZ] > np.percentile(capa[:, VOZ], 80) - 12).mean())
    vuelve = np.flatnonzero(_suave(capa[:, BAJO])[i0:] > np.median(capa[luego, BAJO]) - 4)
    r["bajo_vuelve"] = float(vuelve[0]) if len(vuelve) else float(n - i0)
    return {k: round(float(np.nan_to_num(v)), 4) for k, v in r.items()}


# --- Comparar ---

def _rareza(v: np.ndarray, centro: np.ndarray, ancho: np.ndarray) -> np.ndarray:
    return np.minimum(np.abs(v - centro) / ancho, TOPE)


def referencia(cfg: dict) -> dict | None:
    """Lo normal en los cambios de los DJs. None si todavía hay pocos."""
    from dj_auto.motor import maestros

    if "maestros" not in cfg:
        return None
    x = maestros.cambios(cfg)
    if _cache.get("referencia", (0,))[0] is not x:
        con, r = [c["suena"] for c in x if c.get("suena")], None
        if len(con) >= cfg["maestros"].get("oficio_minimo", 40):
            claves = sorted(set.intersection(*(set(c) for c in con)))
            v = np.array([[c[k] for k in claves] for c in con], float)
            centro = np.median(v, 0)
            ancho = np.percentile(v, 75, 0) - np.percentile(v, 25, 0) + 1e-6
            rara = _rareza(v, centro, ancho)
            r = {"claves": claves, "centro": centro, "ancho": ancho, "rarezas": np.sort(rara.mean(1)),
                 "previas": np.sort(rara[:, [claves.index(k) for k in PREVIAS]].mean(1))}
        _cache["referencia"] = x, r
    return _cache["referencia"][1]


def nota(m: dict[str, float], ref: dict) -> tuple[float, list[str]]:
    """De 0 a 1: parte de los cambios de DJ que son más raros que este. Y lo que más lo aleja de ellos."""
    rara = _rareza(np.array([m[k] for k in ref["claves"]], float), ref["centro"], ref["ancho"])
    peor = [ref["claves"][i] for i in np.argsort(-rara)[:3] if rara[i] > 1.5]
    return float(1 - np.searchsorted(ref["rarezas"], rara.mean()) / len(ref["rarezas"])), peor


def _alrededor(h: dict, beats: np.ndarray, desde: int, hasta: int) -> dict[str, np.ndarray]:
    """Lo típico de una canción entre `desde` y `hasta` beats de cada uno de esos puntos. `nan` donde no queda bastante música."""
    q = beats[:, None] + np.arange(desde, hasta)
    dentro = (q >= 0) & (q < len(h["tiempos"]))
    q, vale = np.clip(q, 0, len(h["tiempos"]) - 1), dentro.sum(1) >= 16
    dentro[~vale] = True          # se borran al final: así la mediana siempre tiene de dónde salir
    datos = np.c_[_db((10 ** (h["db"] / 10)).sum(1)), h["db"]]
    niveles = np.nanmedian(np.where(dentro[..., None], datos[q], np.nan), 1)
    notas = _forma((h["croma"][q] * dentro[..., None]).sum(1) / dentro.sum(1)[:, None])
    niveles[~vale], notas[~vale] = np.nan, np.nan
    return {"todo": niveles[:, 0], "capas": niveles[:, 1:], "notas": notas}


def previa(a: dict, b: dict, tempo: np.ndarray, sale: int, entra: int, ref: dict) -> np.ndarray:
    """La misma nota para todas las uniones de A (filas) con B (columnas), antes de armar ninguna: solo lo que ya se sabe de las dos.

    `sale` y `entra`: beats desde cada fragmento hasta que empieza a irse A y hasta que B queda al frente.
    """
    x, y = _alrededor(a, a["frag"] + sale, -CERCA, -2), _alrededor(b, b["frag"] + entra, 2, CERCA)
    igual = float(np.clip(a["lufs"] - b["lufs"], -9, 9))
    sube = lambda u, v: v[None] + igual - u[:, None]
    lejos = np.abs(np.log2(1 + tempo))
    m = {"energia_sube": sube(x["todo"], y["todo"]), "tempo": 2 ** np.minimum(lejos, np.abs(lejos - 1)) - 1, "notas_igual": x["notas"] @ y["notas"].T}
    m["salto_todo"] = np.abs(m["energia_sube"])
    for k, nombre in ((BATERIA, "bateria"), (BAJO, "bajo"), (MELODIA, "melodia")):
        m["cambia_" + nombre] = np.abs(sube(x["capas"][:, k], y["capas"][:, k]))
    i = [ref["claves"].index(k) for k in PREVIAS]
    rara = np.mean([_rareza(m[k], ref["centro"][j], ref["ancho"][j]) for k, j in zip(PREVIAS, i)], 0)
    nota = 1 - np.searchsorted(ref["previas"], np.nan_to_num(rara, nan=np.inf)) / len(ref["previas"])
    return np.where(np.isfinite(rara), nota, 0.5)        # sin bastante música a los lados no opina


def calificar(m, detector, cfg: dict) -> dict | None:
    """Mide una mezcla recién armada y la compara con los DJs. None si no hay con qué comparar."""
    ref = referencia(cfg)
    if ref is None:
        return None
    borde = int((CERCA + 6) * m.beat)
    p, q = max(0, m.inicio - borde), min(m.a.shape[1], m.fin + borde)
    capas = m.a[:, p:q] + m.b[:, p:q]
    t = np.asarray(detector.analizar(capas.sum(0), FS).tiempos)
    x = medidas(escuchar(capas, t), (m.inicio - p) / FS, (m.fin - p) / FS) if len(t) >= 40 else None
    if x is None:
        return None
    valor, lejos = nota(x, ref)
    return {"nota": round(valor, 3), "lejos": lejos, "suena": x}
