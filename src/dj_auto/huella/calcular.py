"""Huella de una canción: rasgos por beat, por compás y por fragmento de 8 beats."""

from __future__ import annotations

import numpy as np

from dj_auto.analisis.capas import CAPAS, FS
from dj_auto.analisis.volumen import lufs, ponderar
from dj_auto.huella import ganchos, secciones, voz

DESFASE_TIPICO = -0.007  # el detector de beats suele marcar 7 ms después del golpe (mediana de 26 canciones)
PASOS = 4  # divisiones por beat (semicorcheas)
VERSION = 6

# Patrones de un compás en semicorcheas: golpe grave, golpe medio y agudos
PLANTILLAS = {
    "dembow": ("x...x...x...x...", "...x..x....x..x.", ""),
    "cumbia": ("x...x...x...x...", "", "x.xxx.xxx.xxx.xx"),
    "merengue": ("x...x...x...x...", "", "xxxxxxxxxxxxxxxx"),
}
_MAYOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MENOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTAS = ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]


def suavizar(t: np.ndarray, ventana: int = 8) -> np.ndarray:
    """Recta local alrededor de cada beat: quita el temblor del detector y conserva el tempo en vivo."""
    t, salida = np.asarray(t, float), np.array(t, float)
    for i in range(len(t)):
        a, b = max(0, i - ventana), min(len(t), i + ventana + 1)
        k, y = np.arange(a, b) - i, t[a:b]
        p = np.polyfit(k, y, 1)
        malos = np.abs(np.polyval(p, k) - y) > 0.03
        if malos.any() and (~malos).sum() >= 5:
            p = np.polyfit(k[~malos], y[~malos], 1)
        if abs(p[1] - t[i]) < 0.03:
            salida[i] = p[1]
    return salida


def ataques(bateria: np.ndarray, t: np.ndarray, minimo: int = 16) -> tuple[float, float] | None:
    """(segundos entre la rejilla y el ataque real de la batería, claridad de 0 a 1). None si no se puede saber."""
    ms = FS // 1000
    x = bateria.mean(1)
    x = (x[: len(x) // ms * ms].reshape(-1, ms) ** 2).mean(1)      # energía cada 1 ms
    suma = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    i = np.arange(12, len(x) - 12)
    piso = 0.02 * x.mean() + 1e-12
    ataque = np.zeros(len(x))
    # El ataque es donde la energía de los 12 ms siguientes más supera a la de los 12 anteriores
    ataque[i] = np.log((suma[i + 12] - suma[i]) / 12 + piso) - np.log((suma[i] - suma[i - 12]) / 12 + piso)
    centros = np.round(t * FS / ms).astype(int)  # cada paso son 44 muestras, no 1 ms exacto
    centros = centros[(centros > 70) & (centros < len(ataque) - 70)]
    if len(centros) < minimo:
        return None
    v = ataque[centros[:, None] + np.arange(-60, 61)]
    fuerza = v.max(1)
    d = v.argmax(1)[fuerza > np.percentile(fuerza, 40)] - 60
    medio = np.median(d)
    cerca = d[np.abs(d - medio) <= 12]
    if abs(medio) > 45 or not len(cerca):
        return None
    return float(cerca.mean()) * ms / FS, float(np.clip((len(cerca) / len(d) - 0.3) / 0.4, 0, 1))


def desfase_golpes(bateria: np.ndarray, t: np.ndarray) -> float:
    """Corrección de la rejilla. Con golpes poco claros se acerca al valor típico: corregir solo una canción las separaría."""
    r = ataques(bateria, t)
    if r is None:
        return DESFASE_TIPICO
    d, peso = r
    return peso * d + (1 - peso) * DESFASE_TIPICO


def tono(croma: np.ndarray) -> tuple[int, bool, float]:
    """Nota base, si es mayor, y confianza según la ventaja sobre la segunda opción."""
    c = croma - croma.mean()
    puntos = [(float(np.dot(c, np.roll(p - p.mean(), k)) / (np.linalg.norm(c) * np.linalg.norm(p - p.mean()) + 1e-9)), k, m)
              for m, p in ((True, _MAYOR), (False, _MENOR)) for k in range(12)]
    puntos.sort(reverse=True)
    return puntos[0][1], puntos[0][2], float(np.clip(puntos[0][0], 0, 1) * np.clip((puntos[0][0] - puntos[1][0]) * 8 + 0.3, 0, 1))


def _golpes(espectro: np.ndarray, frec: np.ndarray, bajo: float, alto: float) -> np.ndarray:
    banda = np.log1p(100 * espectro[(frec >= bajo) & (frec < alto)])
    flujo = np.maximum(0, np.diff(banda, axis=1, prepend=banda[:, :1])).mean(0)
    return flujo / (np.percentile(flujo, 99) + 1e-9)


def _en_pasos(curva: np.ndarray, cuadros_s: float, pasos_t: np.ndarray, medio: float) -> np.ndarray:
    """Máximo de la curva cerca de cada semicorchea."""
    a = np.clip(((pasos_t - medio) * cuadros_s).round().astype(int), 0, len(curva) - 1)
    ancho = max(1, int(round(2 * medio * cuadros_s)))
    return curva[np.clip(a[:, None] + np.arange(ancho), 0, len(curva) - 1)].max(1)


def calcular(capas: np.ndarray, tiempos: np.ndarray, unos: np.ndarray, cfg: dict) -> dict:
    import librosa
    import soxr

    h = cfg["huella"]
    fs, salto, cuadros_s = h["frecuencia"], h["salto"], h["frecuencia"] / h["salto"]
    t, u = suavizar(tiempos), np.asarray(unos, bool)
    desfase = desfase_golpes(capas[CAPAS.index("bateria")], t)
    t = np.maximum(0, t + desfase)
    duracion = capas.shape[1] / FS
    paso_final = t[-1] + np.median(np.diff(t[-9:]))
    bordes_beat = np.append(t, paso_final)
    n = len(t)

    mono = {c: soxr.resample(capas[k].mean(1), FS, fs) for k, c in enumerate(CAPAS)}
    esp = {c: np.abs(librosa.stft(mono[c], n_fft=1024, hop_length=salto)) for c in ("bateria", "bajo", "voz")}
    frec = librosa.fft_frequencies(sr=fs, n_fft=1024)

    # Ritmo: golpes por capa en cada semicorchea
    pasos_t = np.interp(np.arange(n * PASOS) / PASOS, np.arange(n + 1), bordes_beat)
    medio = float(np.median(np.diff(t))) / PASOS / 2
    curvas = {
        "grave": _golpes(esp["bateria"], frec, 30, 150), "medio": _golpes(esp["bateria"], frec, 200, 2500),
        "agudo": _golpes(esp["bateria"], frec, 5000, 11000), "bajo": _golpes(esp["bajo"], frec, 30, 400),
        "silaba": _golpes(esp["voz"], frec, 200, 4000),
    }
    patron = np.stack([_en_pasos(curvas[k], cuadros_s, pasos_t, medio) for k in ("grave", "medio", "agudo", "bajo")])
    silabas = _en_pasos(curvas["silaba"], cuadros_s, pasos_t, medio).reshape(n, PASOS)

    # Microtiempo: cuánto se adelanta o atrasa la batería respecto a la rejilla
    total = curvas["grave"] + curvas["medio"]
    fuertes = librosa.util.peak_pick(total, pre_max=3, post_max=3, pre_avg=10, post_avg=10, delta=0.15, wait=5) / cuadros_s
    cerca = np.abs(fuertes[:, None] - pasos_t[None]).argmin(1) if len(fuertes) else np.zeros(0, int)
    micro = np.full(n * PASOS, np.nan)
    micro[cerca] = (fuertes - pasos_t[cerca]) * 1000

    # Volumen por beat y capa
    muestras = np.clip((bordes_beat * FS).astype(int), 0, capas.shape[1])
    potencia = np.empty((len(CAPAS), n))
    for k in range(len(CAPAS)):
        suma = np.concatenate([[0.0], np.cumsum((capas[k].astype(np.float64) ** 2).mean(1))])
        potencia[k] = (suma[muestras[1:]] - suma[muestras[:-1]]) / np.maximum(1, np.diff(muestras))
    db = 10 * np.log10(np.maximum(1e-9, potencia))
    mezcla = capas.sum(0)
    pond = (ponderar(mezcla, FS) ** 2).sum(1)
    suma = np.concatenate([[0.0], np.cumsum(pond, dtype=np.float64)])
    energia = -0.691 + 10 * np.log10(np.maximum(1e-7, (suma[muestras[1:]] - suma[muestras[:-1]]) / np.maximum(1, np.diff(muestras))))

    # Brillo de la mezcla completa
    sm = np.abs(librosa.stft(sum(mono.values()), n_fft=1024, hop_length=salto))
    centro = (sm * frec[:, None]).sum(0) / (sm.sum(0) + 1e-9)
    cb = np.clip((bordes_beat * cuadros_s).astype(int), 0, len(centro) - 1)
    por_beat = lambda x: np.array([x[..., a: max(a + 1, b)].mean(-1) for a, b in zip(cb[:-1], cb[1:])])
    brillo = por_beat(centro)

    # Armonía: notas del acompañamiento y de la voz
    salto_c = 1024
    acomp = librosa.feature.chroma_cqt(y=mono["bajo"] + mono["melodia"], sr=fs, hop_length=salto_c)
    croma_voz = librosa.feature.chroma_cqt(y=mono["voz"], sr=fs, hop_length=salto_c)
    cc = np.clip((bordes_beat * fs / salto_c).astype(int), 0, acomp.shape[1] - 1)
    por_c = lambda x: np.array([x[:, a: max(a + 1, b)].mean(1) for a, b in zip(cc[:-1], cc[1:])])
    croma, croma_v = por_c(acomp), por_c(croma_voz)
    k_tono, mayor, c_tono = tono(croma.mean(0))
    triadas = np.array([np.roll(np.isin(np.arange(12), (0, 4 if m else 3, 7)).astype(float), r) for m in (1, 0) for r in range(12)])
    pares = np.array([croma[i: i + 2].mean(0) for i in range(n)])
    centrado = pares - pares.mean(1, keepdims=True)
    parecido = centrado @ (triadas - 0.25).T / (np.linalg.norm(centrado, axis=1, keepdims=True) * np.linalg.norm(triadas - 0.25, axis=1) + 1e-9)
    acorde, c_acorde = parecido.argmax(1), np.clip(parecido.max(1), 0, 1)

    # Voz: zonas, frases, altura y contorno
    nivel_v = voz.nivel_db(capas[CAPAS.index("voz")], FS)
    limite = voz.umbral(nivel_v, h)
    activa = voz.limpiar(nivel_v > limite, h) if limite < 0 else np.zeros(len(nivel_v), bool)
    frases = voz.frases(activa, h)
    vb = np.clip((bordes_beat / voz.CUADRO_S).astype(int), 0, len(activa))
    presencia = np.array([activa[a:b].mean() if b > a else 0 for a, b in zip(vb[:-1], vb[1:])])
    vp = np.clip((np.append(pasos_t, paso_final) / voz.CUADRO_S).astype(int), 0, len(activa) - 1)
    voz_pasos = np.array([activa[a: max(a + 1, b)].mean() for a, b in zip(vp[:-1], vp[1:])])
    f0 = librosa.yin(mono["voz"], fmin=70, fmax=900, sr=fs, frame_length=1024, hop_length=salto)
    con_voz = np.interp(np.arange(len(f0)) / cuadros_s, np.arange(len(activa)) * voz.CUADRO_S, activa) > 0.5
    midi = np.where(con_voz, librosa.hz_to_midi(f0), np.nan)
    altura = np.array([np.nanmedian(x) if np.isfinite(x := midi[a: max(a + 1, b)]).any() else np.nan for a, b in zip(cb[:-1], cb[1:])])

    # Compases, secciones y frases musicales
    ini = np.flatnonzero(u)
    compases = np.array([i for i in ini if i + 4 <= n])
    junta = lambda x: np.array([x[i: i + 4].mean(0) for i in compases])
    cr = junta(croma)
    cr = cr / (np.linalg.norm(cr, axis=1, keepdims=True) + 1e-9)
    z = junta(db.T)
    z = (z - z.mean(0)) / (z.std(0) + 1e-6)
    rasgos = np.hstack([cr * 1.5, z * 0.5])
    limites, _ = secciones.bordes(rasgos)
    lista = secciones.nombrar(limites, rasgos, junta(energia[:, None])[:, 0], junta(presencia[:, None])[:, 0])
    seccion = np.zeros(len(compases), int)
    for k, s in enumerate(lista):
        seccion[s["desde"]: s["hasta"]] = k
    en_seccion = np.arange(len(compases)) - np.array([lista[k]["desde"] for k in seccion])

    # Fragmentos: 8 beats desde cada primer tiempo con dos compases completos
    es_uno = set(ini.tolist())
    frag_c = np.array([k for k, i in enumerate(compases) if i + 8 <= n and i + 4 in es_uno], int)
    frag = compases[frag_c]
    idx = frag[:, None] * PASOS + np.arange(8 * PASOS)
    bloque = lambda x: np.array([x[i: i + 8].mean(0) for i in frag])
    pat = patron[:, idx].transpose(1, 0, 2)
    plantillas = {}
    for nombre, golpes in PLANTILLAS.items():
        puntos = []
        for banda, texto in enumerate(golpes):
            if texto:
                m = np.tile(np.array([c == "x" for c in texto], float), 2)
                x = pat[:, banda] - pat[:, banda].mean(1, keepdims=True)
                m = m - m.mean()
                puntos.append((x * m).sum(1) / (np.linalg.norm(x, axis=1) * np.linalg.norm(m) + 1e-9) if m.any() else x.mean(1) * 0)
        plantillas[nombre] = np.clip(np.mean(puntos, 0), 0, 1)
    with np.errstate(all="ignore"):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            alt = np.array([altura[i: i + 8] for i in frag])
            # La mediana de toda la canción es el retraso propio de la medición
            micro_f = np.nan_to_num(np.nanmedian(np.abs(micro[idx] - np.nanmedian(micro)), 1))
            rango = np.nan_to_num(np.stack([np.nanmin(alt, 1), np.nanmax(alt, 1)], 1))
    coros = [compases[s["desde"]] for s in lista if s["nombre"] == "coro"]
    h = {
        "version": VERSION, "desfase": desfase, "duracion": duracion, "lufs": lufs(mezcla, FS),
        "tiempos": t, "unos": u, "bpm": 60 / np.median(np.diff(t)),
        "tono": np.array([k_tono, int(mayor)]), "confianza_tono": c_tono,
        "acorde": acorde, "confianza_acorde": c_acorde,
        "db": db.T, "energia": energia, "brillo": brillo, "croma": croma, "croma_voz": croma_v,
        "voz_beat": presencia, "voz_pasos": voz_pasos, "frases": frases, "voz_umbral": limite, "altura": altura,
        "compases": compases, "secciones": lista, "seccion": seccion, "en_seccion": en_seccion,
        "frag": frag, "frag_compas": frag_c, "f_patron": pat, "f_micro": micro_f,
        **{f"f_{k}": v for k, v in plantillas.items()},
        "f_bpm": np.array([60 / np.mean(np.diff(bordes_beat[i: i + 9])) for i in frag]),
        "f_voz": bloque(presencia), "f_rango": rango, "f_contorno": np.nan_to_num(alt - np.nanmean(np.where(np.isnan(alt), 0, alt), 1, keepdims=True)),
        "f_silabas": bloque((silabas > 0.25).sum(1).astype(float)),
        "f_croma": bloque(croma), "f_croma_voz": bloque(croma_v),
        "f_energia": bloque(energia), "f_brillo": bloque(brillo), "f_densidad": (pat[:, :3] > 0.25).mean((1, 2)),
        "f_tendencia": np.array([np.polyfit(np.arange(8), energia[i: i + 8], 1)[0] for i in frag]),
        "f_al_coro": np.array([min([c - i for c in coros if c >= i], default=999) for i in frag]),
    }
    return h | ganchos.encontrar(h)
