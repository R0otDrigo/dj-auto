"""Momento hit de cada canción: el pasaje que la gente espera (coro, gancho o drop). Es una estimación.

Suma cuatro señales por ventana de 8 compases: cuánto se repite la voz (melodía y ritmo de sílabas),
cuánta fuerza tiene, cuánto sube respecto a lo anterior y cuánta voz hay. Sin voz, cuenta la música.
"""

from __future__ import annotations

import numpy as np

VENTANA = 8  # compases
MAXIMO = 20


def _z(x: np.ndarray) -> np.ndarray:
    return np.clip((x - np.median(x)) / (1.4826 * np.median(np.abs(x - np.median(x))) + 0.15 * x.std() + 1e-6), -2.5, 2.5)


def _normal(x: np.ndarray) -> np.ndarray:
    y = x - x.mean(0)
    return y / (np.linalg.norm(y, axis=1, keepdims=True) + 1e-9)


def _ventana(x: np.ndarray, largo: int) -> np.ndarray:
    """Media de los próximos `largo` compases."""
    s = np.concatenate([[0.0], np.cumsum(x)])
    a = np.arange(len(x))
    b = np.minimum(a + largo, len(x))
    return (s[b] - s[a]) / (b - a)


def repeticion(h: dict, largo: int = VENTANA) -> np.ndarray:
    """Parecido de cada ventana con sus tres mejores repeticiones en otra parte de la canción."""
    c = h["compases"]
    por_compas = lambda x: np.array([x[i: i + 4].mean(0) for i in c])
    voz = por_compas(h["voz_beat"][:, None])[:, 0]
    silabas = h["voz_pasos"][c[:, None] * 4 + np.arange(16)]
    cantada = np.hstack([_normal(por_compas(h["croma_voz"])), 0.7 * _normal(silabas)])
    musica = np.hstack([_normal(por_compas(h["croma"])), 0.5 * _normal(por_compas(h["db"]))])
    # Con voz manda la voz: el acompañamiento de un loop se repite toda la canción y no dice nada
    peso = np.sqrt(voz[:, None] * voz[None])
    s = peso * (cantada @ cantada.T) / 1.49 + (1 - peso) * 0.6 * (musica @ musica.T) / 1.25
    n = len(c)
    if n < 3 * largo:
        return np.zeros(n)
    d = np.full((n, n), -1.0)
    acum = np.zeros((n + 1, n + 1))
    for i in range(n - 1, -1, -1):  # suma por diagonales
        acum[i, :n] = s[i] + acum[i + 1, 1:]
    m = n - largo + 1
    d[:m, :m] = (acum[:m, :m] - acum[largo:, largo:][:m, :m]) / largo
    i, j = np.indices(d.shape)
    d[np.abs(i - j) < largo] = -1
    r = np.sort(d, 1)[:, -3:].mean(1)
    r[m:] = r[m - 1]
    return r


def encontrar(h: dict) -> dict:
    """Nota de 0 a 1 por compás ('si algo empieza aquí, qué tan hit es') y la lista de momentos hit."""
    c, n = h["compases"], len(h["compases"])
    if n < 3 * VENTANA:
        return {"hit": np.zeros(n), "hits": np.zeros((0, 3))}
    e = np.array([h["energia"][i: i + 4].mean() for i in c])
    v = np.array([h["voz_beat"][i: i + 4].mean() for i in c])
    fuerza, canto = _ventana(e, VENTANA), _ventana(v, VENTANA)
    antes = np.array([e[max(0, i - 4): i].mean() if i else e[0] for i in range(n)])
    subida = _ventana(e, 4) - antes
    con_voz = v.mean() > 0.2
    total = 0.35 * _z(repeticion(h)) + 0.35 * _z(fuerza) + 0.2 * _z(subida) + (0.1 * _z(canto) if con_voz else 0)
    # Solo cuenta si cabe entero y en un inicio natural de frase
    inicio = np.where(h["en_seccion"] == 0, 0.35, np.where(h["en_seccion"] % 4 == 0, 0.0, -0.6))
    total = total + inicio
    total[n - VENTANA + 1:] = -2.5
    nota = 1 / (1 + np.exp(-2.2 * (total - 0.45)))

    hits: list[tuple[int, int, float]] = []
    for i in np.argsort(-total):
        if nota[i] < 0.5 or len(hits) >= 6:
            break
        if h["en_seccion"][i] % 4 or any(i < b and i + VENTANA > a for a, b, _ in hits):
            continue
        # Dura mientras los 4 compases siguientes mantengan la fuerza y el canto, o hasta otro momento hit
        fin = i + VENTANA
        while (fin + 4 <= n and fin - i < MAXIMO and not any(a <= fin < b for a, b, _ in hits)
               and e[fin: fin + 4].mean() > fuerza[i] - 1.0 and v[fin: fin + 4].mean() >= 0.7 * canto[i]):
            fin += 4
        hits.append((int(i), int(fin), float(nota[i])))
    return {"hit": nota, "hits": np.array(sorted(hits)).reshape(-1, 3)}


def con_estructura(h: dict, partes: list[dict]) -> dict:
    """Cambia las secciones y los momentos hit estimados por los que encontró el modelo de estructura.

    Cuenta como hit cada coro y también el instrumental pegado a un coro si es igual de fuerte (drop o metales).
    """
    c, n = h["compases"], len(h["compases"])
    if n < 3 * VENTANA or len(partes) < 3:
        return {}
    x = h["tiempos"][c]
    trozos: list[list] = []   # [compás inicio, fin, nombre]
    for p in partes:
        i, j = (int(np.abs(x - p[k]).argmin()) if p[k] < x[-1] else n for k in ("start", "end"))
        if trozos:
            i = trozos[-1][1]
        if j - i >= 2:
            trozos.append([i, j, p["label"]])
        elif trozos:
            trozos[-1][1] = max(j, trozos[-1][1])
    if not trozos:
        return {}
    trozos[0][0], trozos[-1][1] = 0, n
    seccion, en_seccion = np.zeros(n, int), np.zeros(n, int)
    for k, (i, j, _) in enumerate(trozos):
        seccion[i:j], en_seccion[i:j] = k, np.arange(j - i)
    e = np.array([h["energia"][i: i + 4].mean() for i in c])
    fuerza = np.array([e[i:j].mean() for i, j, _ in trozos])
    hits, previo = [], None
    for k, (i, j, nombre) in enumerate(trozos):
        coro = nombre == "chorus"
        drop = nombre == "inst" and previo is not None and fuerza[k] >= fuerza[previo] - 0.5
        if (coro or drop) and j - i >= 4:
            hits.append((i, j, 0.6 + 0.4 * float((fuerza <= fuerza[k]).mean())))
            previo = k
        else:
            previo = None
    r = {"seccion": seccion, "en_seccion": en_seccion, "partes": trozos,
         "secciones": [{"desde": i, "hasta": j, "nombre": nombre} for i, j, nombre in trozos]}
    if hits:
        nota = np.zeros(n)
        for i, j, v in hits:
            nota[i] = v
        r |= {"hit": nota, "hits": np.array(hits), "coros_seguros": True}
    return r


def bloques(h: dict) -> list[tuple[int, int]]:
    """Momentos hit seguidos, unidos: el modelo parte un coro largo en varios, pero para quien baila es uno solo."""
    salida: list[tuple[int, int]] = []
    for a, b in sorted((int(a), int(b)) for a, b, _ in h["hits"]):
        if salida and h.get("coros_seguros") and a <= salida[-1][1]:
            salida[-1] = salida[-1][0], max(b, salida[-1][1])
        else:
            salida.append((a, b))
    return salida


def corta_coro(h: dict, mas: int) -> np.ndarray:
    """Por fragmento: True si A dejaría el frente en pleno coro. Solo se sabe con el modelo de estructura."""
    k = h["frag_compas"] + mas // 4
    r = np.zeros(len(k), bool)
    if h.get("coros_seguros"):
        for a, b in bloques(h):
            r |= (k > a) & (k < b)
    return r


def promete_coro(h: dict, mas: int, compases: int = 8) -> np.ndarray:
    """Por fragmento: True si A se iría justo antes de su momento hit. La gente ya lo espera: quitárselo se siente como un error."""
    k = h["frag_compas"] + mas // 4
    r = np.zeros(len(k), bool)
    if h.get("coros_seguros"):
        b = bloques(h)
        for a, _ in b:
            r |= (a - k > 0) & (a - k <= compases)
        for _, fin in b:
            r &= k != fin   # si acaba de completar otro, ya puede irse
    return r


def clase_entrada(h: dict, compas: int) -> str:
    """Cómo entra una canción que queda al frente en ese compás: "hit", "antes" del hit o desde el "inicio"."""
    faltan = [int(a) - compas for a, _, _ in h["hits"] if a >= compas - 1]
    if faltan and min(faltan) <= 1:
        return "hit"
    primero = int(h["hits"][:, 0].min()) if len(h["hits"]) else len(h["compases"]) // 3
    if compas < primero and compas <= 0.2 * len(h["compases"]):
        return "inicio"
    return "antes"


def al_entrar(h: dict, mas: int, tipo: str = "hit") -> np.ndarray:
    """Por fragmento: qué tan buena es la entrada si B queda al frente `mas` beats después de su inicio.

    `tipo`: "hit" entra en el momento fuerte, "antes" lo prepara y "inicio" deja sonar la canción desde su comienzo.
    """
    k = h["frag_compas"] + mas // 4
    r = np.full(len(k), 0.15)
    if tipo == "inicio":
        n = 0.2 * len(h["compases"])
        es = np.array([clase_entrada(h, int(x)) == "inicio" for x in k])
        return np.where(es, 1.0 - 0.4 * k / max(1.0, n), r)
    pesos = [0.5, 0.9, 1.0] if tipo == "antes" else [1.0, 0.8, 0.65]
    for a, _, nota in h["hits"]:
        falta = a - k
        valor = np.select([falta == 0, falta == 4, falta == 8], pesos, 0.0)
        r = np.maximum(r, valor * (0.6 + 0.4 * nota))
    return r


def al_salir(h: dict, mas: int) -> np.ndarray:
    """Por fragmento: 1 si A acaba de completar su momento hit; casi 0 si se corta a la mitad."""
    k = h["frag_compas"] + mas // 4
    r = np.full(len(k), 0.35)
    for a, b, nota in h["hits"]:
        pasado = k - b
        valor = np.select([pasado == 0, (pasado > 0) & (pasado <= 4), (pasado > 4) & (pasado <= 8)], [1.0, 0.8, 0.6], 0.0)
        r = np.maximum(r, valor * (0.6 + 0.4 * nota))
    uniones = [b for _, b, _ in h["hits"]]
    for a, b in bloques(h):
        # Entre dos coros pegados el hit no ha terminado; si no queda otra, ahí se corta menos feo que a la mitad
        r = np.where((k > a) & (k < b), np.where(np.isin(k, uniones), 0.2, 0.05), r)
    return r
