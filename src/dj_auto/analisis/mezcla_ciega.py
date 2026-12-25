"""Los cambios de una mezcla de DJ sin conocer sus canciones.

Una canción se repite a sí misma: sus acordes, su batería y su bajo vuelven cada pocos compases. Donde lo que viene no se parece a nada de
lo que acaba de sonar, cambió la canción. Y para medir ese cambio, lo de antes y lo de después sirven de muestra de cada una.
Mide bien la batería, el bajo y la melodía. La voz no: una frase cantada no se repite, y sin conocer la canción no se sabe de quién es.
"""

from __future__ import annotations

import numpy as np

from dj_auto.analisis.capas import FS
from dj_auto.analisis.mezcla_dj import BAJO, BATERIA, MELODIA, SALTO, VENTANA

SEGUIDOS = 16       # beats que deben coincidir en orden para decir que algo ya sonó
MIRA = 48           # beats que se miden a cada lado del cambio
MUESTRA = 56        # beats de muestra de cada canción, además de los que se miden
PENA, FINGE = 0.06, 2.0     # cuánto debe mejorar "suenan las dos" para creerlo, y cuántas veces lo que mejora de mentira


def notas(capas: np.ndarray, tiempos: np.ndarray) -> np.ndarray:
    """Las 12 notas de cada beat (beats, 12), solo del bajo y la melodía."""
    import librosa
    import soxr

    fs = FS // 2
    c = librosa.feature.chroma_stft(y=soxr.resample((capas[BAJO] + capas[MELODIA]).mean(1), FS, fs), sr=fs, n_fft=VENTANA, hop_length=SALTO)
    q = np.clip((tiempos * fs / SALTO).astype(int), 0, c.shape[1] - 1)
    return np.stack([c[:, a: max(a + 1, b)].mean(1) for a, b in zip(q[:-1], q[1:])]).astype(np.float32)


# --- Encontrar ---

def _norma(x: np.ndarray) -> np.ndarray:
    x = x - x.mean(1, keepdims=True)
    return x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-9)


def _vistas(bandas: np.ndarray, notas_: np.ndarray) -> list[np.ndarray]:
    """Cuatro formas de describir cada beat: notas, batería, bajo y melodía. Se comparan contra lo normal en esa mezcla."""
    r = [_norma(notas_)]
    for k in (BATERIA, BAJO, MELODIA):
        p = bandas[:, k]
        db = 10 * np.log10(p + 1e-4 * np.percentile(p.sum(1), 95) / p.shape[1] + 1e-12)
        if k != BATERIA:       # de la batería importa en qué mitad del beat cae cada golpe
            db = (db[:, : db.shape[1] // 2] + db[:, db.shape[1] // 2:]) / 2
        r.append(_norma((db - np.median(db, 0)) / (db.std(0) + 1e-6)))
    return r


def vuelve(x: np.ndarray, ventana: int) -> np.ndarray:
    """Por beat: cuánto de lo que viene en `ventana` beats ya se había oído en los de antes, y al revés. Bajo = canción nueva."""
    n, largo, v = len(x), 2 * ventana, SEGUIDOS
    d = np.zeros((n, largo + 1), np.float32)
    for atras in range(1, min(largo, n - 1) + 1):
        d[atras:, atras] = (x[atras:] * x[:-atras]).sum(1)
    suma, seguidos, r = np.cumsum(np.vstack([np.zeros((1, largo + 1)), d]), 0), np.full_like(d, -1), np.full(n, np.nan)
    if n < largo:
        return r
    seguidos[: n - v + 1] = (suma[v:] - suma[:-v]) / v
    viene, antes = np.meshgrid(np.arange(ventana - v + 1), np.arange(ventana - v + 1), indexing="ij")
    for c in range(ventana, n - ventana + 1):
        m = seguidos[c + viene, viene + antes + v]
        r[min(c, n - 1)] = (m.max(1).mean() + m.max(0).mean()) / 2
    return r


def cortes(bandas: np.ndarray, notas_: np.ndarray, cfg: dict) -> list[int]:
    """Los beats donde cambia la canción, en orden."""
    mc = cfg["maestros"]
    u = np.mean([vuelve(x, mc["vuelve_beats"]) for x in _vistas(bandas, notas_)], 0)
    r: list[int] = []
    for c in np.argsort(np.where(np.isfinite(u), u, np.inf)):
        if not u[c] < mc["vuelve_maximo"]:
            break
        if all(abs(c - x) >= mc["cambio_minimo_beats"] for x in r):
            r.append(int(c))
    r.sort()
    lados = list(zip([0, *r], r, [*r[1:], len(bandas)]))
    return [c for a, c, b in lados if claridad(bandas, c, (a, b)) >= mc["claridad_minima"]]


# --- Medir ---

def _muestras(x: np.ndarray, desde: int, hasta: int) -> np.ndarray:
    """Un compás empezando en cada beat del tramo (compases, 4 beats por bandas)."""
    return np.stack([x[i: i + 4].reshape(-1) for i in range(desde, hasta - 3)])


def _falta(m: np.ndarray, en: np.ndarray, x: np.ndarray, a: tuple[int, int], b: tuple[int, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Qué parte de cada compás de `m` queda sin explicar solo con A, solo con B y con las dos a la vez (0 a 1).

    `en`: en qué beat empieza cada compás. `a` y `b`: tramos de `x` donde suena cada una. Un compás nunca se explica consigo mismo.
    """
    ma, mb = _muestras(x, *a), _muestras(x, *b)
    peso = 1 / (m.mean(0) + ma.mean(0) + mb.mean(0) + 1e-12) ** 2       # cada banda opina igual: si no, mandarían los graves
    lejos = lambda t: np.abs(en[:, None] - np.arange(t[0], t[1] - 3)[None]) >= 4
    todo, aa, bb = ((y * y * peso).sum(1) + 1e-12 for y in (m, ma, mb))
    am, bm, ab = (m * peso) @ ma.T * lejos(a), (m * peso) @ mb.T * lejos(b), (ma * peso) @ mb.T
    solo_a, solo_b = 1 - (am**2 / aa).max(1) / todo, 1 - (bm**2 / bb).max(1) / todo
    det = aa[:, None] * bb[None] - ab**2
    firme = det > 0.05 * aa[:, None] * bb[None]     # si las dos muestras son casi iguales, no se pueden separar
    det, dos = np.where(firme, det, 1), np.minimum(solo_a, solo_b)
    for n in range(len(m)):
        u, w = am[n][:, None], bm[n][None]
        va, vb = (u * bb[None] - w * ab) / det, (w * aa[:, None] - u * ab) / det
        explica = np.where(firme & (va > 0) & (vb > 0) & (u > 0) & (w > 0), va * u + vb * w, 0).max()
        dos[n] = min(dos[n], 1 - explica / todo[n])
    return solo_a, solo_b, dos


def _solas(x: np.ndarray, a: tuple[int, int], b: tuple[int, int]) -> tuple[float, float]:
    """Donde solo suena una de las dos: cuánto peor la explica la otra, y cuánto mejora de mentira al juntarlas."""
    ia, ib = np.arange(a[0], a[1] - 3, 4), np.arange(b[0], b[1] - 3, 4)
    en, n = np.r_[ia, ib], len(ia)
    fa, fb, dos = _falta(np.stack([x[i: i + 4].reshape(-1) for i in en]), en, x, a, b)
    return float(np.median(fb[:n] - fa[:n]) + np.median(fa[n:] - fb[n:])) / 2, float(np.median(np.r_[fa[:n], fb[n:]] - dos))


def claridad(bandas: np.ndarray, c: int, lados: tuple[int, int]) -> float:
    """Cuánto se distinguen la batería y el bajo de antes y de después. Si son los mismos, es otra parte de la misma canción."""
    a = max(lados[0] + 4, c - MIRA * 2), max(lados[0] + 20, c - 32)
    b = min(lados[1] - 20, c + 32), min(lados[1] - 4, c + MIRA * 2)
    if a[1] - a[0] < 12 or b[1] - b[0] < 12:
        return 0.0
    return float(np.mean([_solas(bandas[:, k], a, b)[0] for k in (BATERIA, BAJO)]))


def _relevo(solo_a: np.ndarray, solo_b: np.ndarray, dos: np.ndarray, mudo: np.ndarray) -> tuple[int, int]:
    """En qué compás se va A y en cuál llega B: primero A sola, después las dos o silencio, y al final B sola."""
    n = len(solo_a)
    sa, sb, sd, sm = (np.r_[0, np.cumsum(x)] for x in (solo_a, solo_b, dos, np.where(mudo, 0.0, 1.0)))
    mejor = (np.inf, 0, 0)
    for i in range(n + 1):
        for j in range(i, n + 1):
            fuera = sa[i] + sb[n] - sb[j]
            mejor = min(mejor, (fuera + sd[j] - sd[i], j, i), key=lambda x: x[0])
            if j > i:
                mejor = min(mejor, (fuera + sm[j] - sm[i], i, j), key=lambda x: x[0])
    return mejor[1], mejor[2]


def medir(bandas: np.ndarray, unos: np.ndarray, c: int, lados: tuple[int, int]) -> dict | None:
    """El cambio del beat `c` como un plan de fusión, solo con lo que se mide bien. `lados`: los cambios vecinos.

    `juntas`: compases desde que se oye algo de B hasta que se calla A. Con 0, una terminó y la otra empezó.
    `inicio`: el beat donde empieza a moverse algo. Un relevo lento se nota cuando ya va por la mitad, así que el largo sale algo corto.
    """
    cerca = np.arange(max(0, c - 64), min(len(bandas), c + 64))
    fase = int(np.bincount(cerca[unos[cerca]] % 4, minlength=4).argmax())
    ini = max(lados[0] + 8, c - MIRA)
    ini += (fase - ini) % 4
    n = (min(lados[1] - 8, c + MIRA, len(bandas) - 4) - ini) // 4
    if n < 8:
        return None
    fin = ini + 4 * n
    a = max(lados[0] + 4, ini - MUESTRA), min(c - 24, ini + 16)
    b = max(c + 24, fin - 16), min(lados[1] - 4, fin + MUESTRA)
    if a[1] - a[0] < 16 or b[1] - b[0] < 16:
        return None
    sale, entra, en = {}, {}, ini + 4 * np.arange(n)
    for k in (BATERIA, BAJO, MELODIA):
        x = bandas[:, k]
        m = x[ini:fin].reshape(n, -1)
        mudo = m.sum(1) < 0.03 * np.percentile(m.sum(1), 75) + 1e-12
        solo_a, solo_b, dos = (np.where(mudo, 0.1, y) for y in _falta(m, en, x, a, b))
        sale[k], entra[k] = _relevo(solo_a, solo_b, dos + PENA + FINGE * _solas(x, a, b)[1], mudo)
    base, bajo = ((sale[k] + entra[k]) / 2 for k in (BATERIA, BAJO))
    # La base se releva en un punto; la melodía es la que se cruza
    primero, ultimo = min(base, bajo, entra[MELODIA]), max(base, bajo, sale[MELODIA])
    primero, compases = int(np.floor(primero)), int(np.ceil(ultimo) - np.floor(primero))
    lugar = lambda x: int(np.clip(round(x - primero), 0, compases))
    return {"inicio": ini + 4 * primero, "juntas": max(0, max(sale.values()) - min(entra.values())), "plan": {"compases": compases, "base": lugar(base), "bajo": lugar(bajo), "sale": lugar(sale[MELODIA]), "entra": lugar(entra[MELODIA])}}
