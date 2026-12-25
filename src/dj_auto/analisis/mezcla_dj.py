"""Lee una mezcla larga hecha por un DJ: qué canciones de la biblioteca suenan y cómo pasa de una a otra.

La mezcla es un solo archivo. Se compara beat por beat con cada canción ya analizada, y en cada cambio se calcula cuánto
suena cada instrumento de la que se va y de la que llega. De ahí sale un plan en compases, igual a los de la fusión por pistas.
"""

from __future__ import annotations

import numpy as np

from dj_auto.analisis.capas import CAPAS, FS

BATERIA, BAJO, MELODIA, VOZ = range(4)
SALTO, VENTANA = 1024, 4096       # del espectro con que se reconoce, a la mitad de la frecuencia
BANDAS = 48


# --- Reconocer ---

def rasgos(mono: np.ndarray, fs: int, tiempos: np.ndarray) -> np.ndarray:
    """Notas y timbre de cada beat (beats, 25), sin comparar todavía con nadie."""
    import librosa

    s = np.abs(librosa.stft(mono, n_fft=VENTANA, hop_length=SALTO)) ** 2
    notas = librosa.feature.chroma_stft(S=s, sr=fs, n_fft=VENTANA)
    timbre = librosa.feature.mfcc(S=librosa.power_to_db(librosa.feature.melspectrogram(S=s, sr=fs)), n_mfcc=14)[1:]
    bordes = np.append(tiempos, tiempos[-1] + np.median(np.diff(tiempos[-9:])))
    q = np.clip((bordes * fs / SALTO).astype(int), 0, s.shape[1] - 1)
    x = np.vstack([notas, timbre])
    return np.stack([x[:, a: max(a + 1, b)].mean(1) for a, b in zip(q[:-1], q[1:])]).astype(np.float32)


def comparable(x: np.ndarray, tonos: int = 0) -> np.ndarray:
    """Los mismos rasgos en una escala común: el producto de dos beats es su parecido, de -1 a 1. `tonos`: semitonos que se corre."""
    c = np.roll(x[:, :12], tonos, 1)
    c = c - c.mean(1, keepdims=True)
    m = (x[:, 12:] - x[:, 12:].mean(0)) / (x[:, 12:].std(0) + 1e-6)
    return np.hstack([y / (np.linalg.norm(y, axis=1, keepdims=True) + 1e-9) for y in (c, m)]).astype(np.float32) / 2**0.5


def alinear(mezcla: np.ndarray, cancion: np.ndarray, ventana: int) -> tuple[np.ndarray, np.ndarray]:
    """Para cada beat de la mezcla, el mejor parecido con esta canción en `ventana` beats seguidos, y en qué beat de ella va."""
    n, k, m = len(mezcla), len(cancion), ventana // 2
    d = np.pad(mezcla @ cancion.T, m)
    suma = np.zeros((n + 2 * m + 1, k + 2 * m + 1), np.float32)
    for i in range(len(d)):      # suma en diagonal: las dos avanzan juntas
        suma[i + 1, 1:] = suma[i, :-1] + d[i]
    s = (suma[2 * m:, 2 * m:] - suma[:-2 * m, :-2 * m])[:n, :k] / (2 * m)
    j = s.argmax(1)
    return s[np.arange(n), j], j


def tramos(parecidos: np.ndarray, lugares: np.ndarray, cfg: dict) -> list[dict]:
    """Qué canción suena en cada tramo. `parecidos` y `lugares`: (canciones, beats). Lo que no se parece a ninguna queda sin nombre.

    `corre`: en cada beat del tramo, cuántos beats va la mezcla por delante de esa canción. Cambia si el DJ repite o salta.
    Una canción de verdad avanza pareja con la mezcla; un parecido por casualidad salta de un lado a otro.
    """
    mc, n = cfg["maestros"], parecidos.shape[1]
    gana = parecidos.argmax(0)
    nota, corre = parecidos[gana, np.arange(n)], np.arange(n) - lugares[gana, np.arange(n)]
    partes, i = [], 0
    while i < n:
        j = i + 1
        while j < n and gana[j] == gana[i] and abs(corre[j] - corre[j - 1]) <= 1:
            j += 1
        if j - i >= mc["tramo_beats"] and nota[i:j].mean() >= mc["parecido_minimo"]:
            partes.append({"cancion": int(gana[i]), "desde": i, "hasta": j, "corre": corre[i:j], "parecido": float(nota[i:j].mean())})
        i = j
    juntos: list[dict] = []
    for p in partes:   # un loop o un salto dentro de la misma canción no es un cambio
        if juntos and juntos[-1]["cancion"] == p["cancion"] and p["desde"] - juntos[-1]["hasta"] <= mc["hueco_beats"]:
            hueco = np.full(p["desde"] - juntos[-1]["hasta"], juntos[-1]["corre"][-1])
            juntos[-1] |= {"hasta": p["hasta"], "corre": np.concatenate([juntos[-1]["corre"], hueco, p["corre"]]), "parecido": max(juntos[-1]["parecido"], p["parecido"])}
        else:
            juntos.append(p)
    return juntos


# --- Medir un cambio ---

def bandas(capa: np.ndarray, tiempos: np.ndarray) -> np.ndarray:
    """Potencia de una capa por beat, en dos mitades y 48 bandas: (beats, 96). Un beat fuera de la canción (nan) es silencio."""
    from scipy.signal import stft

    n = len(tiempos) - 1
    r = np.zeros((n, 2, BANDAS), np.float32)
    dentro = np.flatnonzero(np.isfinite(tiempos[:-1]) & np.isfinite(tiempos[1:]))
    if not len(dentro) or not len(capa):
        return r.reshape(n, -1)
    ini = max(0, int(np.nanmin(tiempos) * FS) - 2048)
    x = capa[ini: int(np.nanmax(tiempos) * FS) + 4096].mean(1)
    if len(x) < 2048:
        return r.reshape(n, -1)
    f, _, z = stft(x, FS, nperseg=2048, noverlap=1536, boundary=None, padded=False)
    p = np.abs(z) ** 2
    cual = np.digitize(f, np.geomspace(40, 12000, BANDAS + 1)) - 1
    p = np.stack([p[cual == b].sum(0) if (cual == b).any() else np.zeros(p.shape[1]) for b in range(BANDAS)])
    cuadro = lambda s: int(np.clip((s * FS - ini - 1024) / 512, 0, p.shape[1] - 1))
    for i in dentro:
        a, b = tiempos[i], tiempos[i + 1]
        for k, (u, v) in enumerate(((a, (a + b) / 2), ((a + b) / 2, b))):
            u, v = cuadro(u), cuadro(v)
            r[i, k] = p[:, u: max(u + 1, v)].mean(1)
    return r.reshape(n, -1)


def repartir(m: np.ndarray, a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Cuánto de `a` y cuánto de `b` hay en `m`, por compás y nunca negativo. Es potencia: 1 = suena como en la original."""
    junta = lambda x: x.sum(1).reshape(-1, 4).sum(1)
    peso = 1 / (m.mean(0) + a.mean(0) + b.mean(0) + 1e-12) ** 2      # cada banda opina igual: si no, mandarían los graves
    aa, bb, ab, am, bm = (junta(x * y * peso) for x, y in ((a, a), (b, b), (a, b), (a, m), (b, m)))
    solo_a, solo_b = am / np.maximum(aa, 1e-9), bm / np.maximum(bb, 1e-9)
    det = aa * bb - ab**2
    firme = det > 0.02 * aa * bb + 1e-12     # si las dos suenan casi igual, no se pueden separar
    x, y = (u / np.where(firme, det, 1) for u in (am * bb - bm * ab, bm * aa - am * ab))
    dos, mejor_a = firme & (x >= 0) & (y >= 0), solo_a * am >= solo_b * bm
    return np.where(dos, x, np.where(mejor_a, solo_a, 0)), np.where(dos, y, np.where(mejor_a, 0, solo_b))


def _con_vuelta(z: np.ndarray, suena: np.ndarray, final: bool) -> np.ndarray:
    """`z` (beats, bandas) con sus compases callados llenos de su compás típico: los últimos de A o los primeros de B.

    Un DJ deja en vuelta el final de A o el principio de B: eso no está en ese lugar de la canción, pero se le parece.
    """
    x, hay = z.reshape(len(suena), 4, -1), np.flatnonzero(suena)
    if len(hay) < 4:
        return z
    tipico = x[hay[-8:] if final else hay[:8]].mean(0)
    return np.where(suena[:, None, None], x, tipico).reshape(z.shape)


def volumenes(mezcla: np.ndarray, a: np.ndarray, b: np.ndarray, tm: np.ndarray, ta: np.ndarray, tb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Volumen de cada capa de A y de B en cada compás (4, compases): 1 = como suena cuando está sola. `nan`: esa canción no toca nada ahí.

    `tm`, `ta`, `tb`: segundos de cada beat en la mezcla, en A y en B, desde un primer tiempo. El tramo empieza con A sola y termina con B sola.
    """
    n = (len(tm) - 1) // 4
    ga, gb = np.zeros((2, len(CAPAS), n))
    toca = np.zeros((2, len(CAPAS), n), bool)
    for k in range(len(CAPAS)):
        m, x, y = (bandas(c[k], t[: 4 * n + 1]) for c, t in ((mezcla, tm), (a, ta), (b, tb)))
        for quien, z in enumerate((x, y)):
            p = z.sum(1).reshape(-1, 4).mean(1)
            toca[quien, k] = p > 0.02 * np.percentile(p, 90) + 1e-12
        if k != VOZ:         # una frase cantada no se parece a otra
            x, y = _con_vuelta(x, toca[0, k], True), _con_vuelta(y, toca[1, k], False)
        ga[k], gb[k] = repartir(m, x, y)
    for g, si, atras in ((ga, toca[0], 1), (gb, toca[1], -1)):       # cada una suena entera cerca de un tercio del tramo o más: de ahí sale su volumen normal
        g /= max(1e-6, float(np.percentile(g[si], 80))) if si.any() else 1.0
        for k, (x, s) in enumerate(zip(g[:, ::atras], si[:, ::atras])):
            # Una vuelta cuenta si se oye claro y está pegada a lo último que tocó A, o a lo primero que toca B
            firme = np.flatnonzero(s & (x >= 0.25))      # es potencia: la mitad del volumen
            fin = int(firme[-1]) + 1 if len(firme) else 0
            while k != VOZ and len(firme) and fin < n and not s[fin] and x[fin] >= 0.25:
                s[fin], fin = True, fin + 1
            x[~s] = np.nan
    return np.sqrt(ga), np.sqrt(gb)


def _escalon(x: np.ndarray, entra: bool) -> int | None:
    """El compás en que la capa aparece (`entra`) o se va. None si su canción no la toca.

    Se busca el escalón que mejor explica todos los compases: un parecido suelto entre las dos canciones no lo mueve.
    """
    hay = np.flatnonzero(np.isfinite(x))
    if not len(hay):
        return None
    y = np.clip(x[hay], 0, 1)
    si, no = np.r_[0, np.cumsum(1 - y)], np.r_[0, np.cumsum(y)]     # lo que falla si suena, y si calla, hasta cada compás
    if entra:
        n = int(np.argmin(no + si[-1] - si))
        return int(hay[n]) if n < len(hay) else None
    n = int(np.argmin(si + no[-1] - no))
    return int(hay[n - 1]) + 1 if n else 0


def _rampa(x: np.ndarray, c: int, entra: bool) -> tuple[int, int]:
    """Compases a medio volumen pegados al escalón `c`, antes y después: ahí la capa entra o se va de a poco.

    Una rampa de verdad se ve de los dos lados. Si solo hay algo donde la capa ya no suena, es un parecido con la otra canción.
    """
    medio = lambda i: 0 <= i < len(x) and 0.25 < np.nan_to_num(x[i]) < 0.75
    antes, despues = (next((n for n in range(4) if not medio(donde(n))), 4) for donde in (lambda n: c - 1 - n, lambda n: c + n))
    suena, calla = (despues, antes) if entra else (antes, despues)
    calla = calla if suena else 0
    return (calla, suena) if entra else (suena, calla)


def _asoma(x: np.ndarray, c: int) -> int:
    """Compases seguidos en que la batería de B se oye bajito antes de tomar el relevo: los platillos."""
    n = next((n for n in range(4) if not (c - 1 - n >= 0 and 0.12 < np.nan_to_num(x[c - 1 - n]) < 0.75)), 4)
    return n if n >= 2 else 0


def plan(ga: np.ndarray, gb: np.ndarray) -> dict | None:
    """Los volúmenes por compás contados como un plan de fusión. None si no se ve a las dos canciones.

    Empieza cuando el DJ mueve la primera capa, de A o de B, y termina cuando A ya no está y B tiene su base.
    """
    fuera, dentro = [_escalon(x, False) for x in ga], [_escalon(x, True) for x in gb]
    if all(x is None for x in fuera) or all(x is None for x in dentro):
        return None
    # Una capa de A que se acaba sola, porque su canción ya no la toca, no es una decisión del DJ
    la_saca = [c is not None and np.isfinite(ga[k][c: c + 2]).any() for k, c in enumerate(fuera)]
    va = [_rampa(ga[k], c, False) if c is not None else (0, 0) for k, c in enumerate(fuera)]
    llega = [_rampa(gb[k], c, True) if c is not None else (0, 0) for k, c in enumerate(dentro)]
    asoma = _asoma(gb[BATERIA], dentro[BATERIA]) if dentro[BATERIA] is not None else 0
    primero = min(c - max(llega[k][0], asoma if k == BATERIA else 0) for k, c in enumerate(dentro) if c is not None)
    ini = min([primero, *(max(primero - 8, c - va[k][0]) for k, c in enumerate(fuera) if la_saca[k])])
    fin = max(c + va[k][1] for k, c in enumerate(fuera) if c is not None)
    fin = max([fin, *(dentro[k] + llega[k][1] for k in (BATERIA, BAJO, MELODIA) if dentro[k] is not None and dentro[k] <= fin + 4)])
    if primero - max(c for c in fuera if c is not None) >= 2:      # en medio suena algo que no es ninguna de las dos: no se sabe qué pasó
        return None
    n = max(0, fin - ini)
    lugar = lambda x: int(np.clip(round(x), 0, n))

    def releva(k: int) -> int:
        x = [c - ini for c, vale in ((fuera[k], la_saca[k]), (dentro[k], dentro[k] is not None)) if vale]
        return lugar(np.mean(x)) if x else n

    juntas = fuera[BATERIA] - dentro[BATERIA] if None not in (fuera[BATERIA], dentro[BATERIA]) else 0
    cerca = lambda x, opciones: min(opciones, key=lambda o: abs(o - x))
    return {"compases": n, "inicio": ini, "base": releva(BATERIA), "bajo": releva(BAJO), "percusion": cerca(max(juntas / 2, asoma), (0, 2, 4)),
            "sale": lugar(fuera[MELODIA] + va[MELODIA][1] - ini) if fuera[MELODIA] is not None else n,
            "entra": lugar(dentro[MELODIA] - llega[MELODIA][0] - ini) if dentro[MELODIA] is not None else 0,
            "baja": cerca(sum(va[MELODIA]), (1, 2, 4)), "sube": cerca(sum(llega[MELODIA]), (1, 2, 4)),
            "calla": lugar(fuera[VOZ] - ini) if fuera[VOZ] else 0, "voz": lugar(dentro[VOZ] - ini) if dentro[VOZ] is not None else n}


def rato_sin_voz(ga: np.ndarray, gb: np.ndarray) -> int:
    """Compases seguidos en que no canta nadie, entre la última frase de A y la primera de B."""
    a, b = _escalon(ga[VOZ], False), _escalon(gb[VOZ], True)
    return max(0, b - a) if a and b is not None else 0
