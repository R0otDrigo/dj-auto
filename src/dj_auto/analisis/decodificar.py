"""Busca la secuencia de beats y compases más probable para toda la canción.

El modelo da una probabilidad cada 20 ms y no obliga a que el pulso sea continuo. Aquí se resuelve
con programación dinámica: primero el pulso y después la cuenta 1-2-3-4 (Viterbi).
"""

from __future__ import annotations

import numpy as np


def periodos_locales(picos: np.ndarray, total: int, fps: int, cfg: dict) -> np.ndarray:
    """Distancia esperada entre beats, en cuadros, para cada cuadro de la canción."""
    intervalos = np.diff(picos)
    base = np.median(intervalos[intervalos >= 0.2 * fps])
    # Si la canción mezcla un tempo con su doble, se elige el que cae en el rango preferido
    for factor in (0.5, 2.0):
        mezcla = np.mean(np.abs(intervalos / (base * factor) - 1) < cfg["tolerancia_intervalo"])
        bajo, alto = cfg["bpm_preferido"]
        actual, otro = 60 * fps / base, 60 * fps / (base * factor)
        if mezcla > cfg["mezcla_octavas"] and not bajo <= actual <= alto and bajo <= otro <= alto:
            base *= factor
            break
    centros = (picos[:-1] + picos[1:]) / 2
    # Los intervalos a mitad o doble también informan del tempo una vez llevados a la misma octava
    llevados = intervalos * 2.0 ** np.round(np.log2(base / np.maximum(intervalos, 1)))
    buenos = np.abs(llevados / base - 1) < 2 * cfg["tolerancia_intervalo"]
    if buenos.sum() < 4:
        return np.full(total, base)
    c, v = centros[buenos], llevados[buenos]
    medio = cfg["ventana_local_beats"] // 2
    suave = np.array([v[max(0, i - medio): i + medio + 1].mean() for i in range(len(v))])
    return np.interp(np.arange(total), c, suave)


def pulso(prob: np.ndarray, periodos: np.ndarray, rigidez: float) -> np.ndarray:
    """Camino de beats que maximiza la probabilidad y castiga los cambios de tempo."""
    n = len(prob)
    puntaje, anterior = prob.astype(float).copy(), np.full(n, -1)
    for i in range(n):
        p = periodos[i]
        saltos = np.arange(max(1, int(p * 0.5)), int(p * 2) + 1)
        saltos = saltos[saltos <= i]
        if len(saltos) == 0:
            continue
        opciones = puntaje[i - saltos] - rigidez * np.log(saltos / p) ** 2
        k = int(opciones.argmax())
        if opciones[k] > 0:
            puntaje[i] += opciones[k]
            anterior[i] = i - saltos[k]
    i = int(puntaje.argmax())
    camino = [i]
    while anterior[i] >= 0:
        i = int(anterior[i])
        camino.append(i)
    return np.array(camino[::-1])


def compases(prob_uno: np.ndarray, compas: int, prob_salto: float, limite: float) -> np.ndarray:
    """Posición de cada beat en el compás. Romper la cuenta exige evidencia de varios compases."""
    p = np.clip(prob_uno, limite, 1 - limite)
    evidencia = np.tile(np.log(1 - p)[:, None], (1, compas))
    evidencia[:, 0] = np.log(p)
    paso = np.full((compas, compas), np.log(prob_salto / (compas - 1)))
    for i in range(compas):
        paso[i, (i + 1) % compas] = np.log(1 - prob_salto)
    puntaje, atras = evidencia[0].copy(), np.zeros((len(p), compas), dtype=int)
    for k in range(1, len(p)):
        opciones = puntaje[:, None] + paso
        atras[k] = opciones.argmax(0)
        puntaje = opciones.max(0) + evidencia[k]
    estados = [int(puntaje.argmax())]
    for k in range(len(p) - 1, 0, -1):
        estados.append(int(atras[k][estados[-1]]))
    return np.array(estados[::-1])


def acuerdo(a: np.ndarray, b: np.ndarray, tolerancia: float) -> float:
    """F1 entre dos listas de posiciones: 1 si coinciden todas, 0 si ninguna."""
    if len(a) == 0 or len(b) == 0:
        return 0.0
    cerca = lambda x, y: np.mean(np.abs(x[:, None] - y[None]).min(1) <= tolerancia)
    p, r = cerca(a, b), cerca(b, a)
    return float(2 * p * r / (p + r)) if p + r else 0.0


def decodificar(logits_beat, logits_uno, picos_beat, picos_uno, fps: int, cfg: dict):
    """Devuelve cuadros de beats, máscara de primeros tiempos y las dos confianzas."""
    picos_beat, picos_uno = np.asarray(picos_beat, float), np.asarray(picos_uno, float)
    if len(picos_beat) < 8:
        return picos_beat, np.isin(picos_beat, picos_uno), 0.0, 0.0
    sig = lambda x: 1 / (1 + np.exp(-np.clip(x, -50, 50)))
    pb, pu = sig(np.asarray(logits_beat, float)), sig(np.asarray(logits_uno, float))
    beats = pulso(pb, periodos_locales(picos_beat, len(pb), fps, cfg), cfg["rigidez_tempo"])

    # Sin inventar beats antes de que empiece el ritmo ni después de que termine
    cercania = np.abs(beats[:, None] - picos_beat[None]).min(1)
    reales = np.flatnonzero(cercania <= 2)
    if len(reales) < 8:
        return picos_beat, np.isin(picos_beat, picos_uno), 0.0, 0.0
    beats, cercania = beats[reales[0]: reales[-1] + 1], cercania[reales[0]: reales[-1] + 1]
    mas_cerca = picos_beat[np.abs(beats[:, None] - picos_beat[None]).argmin(1)]
    beats = np.where(cercania <= 2, mas_cerca, beats).astype(float)

    cuadro = np.round(beats).astype(int)
    vecinos = np.stack([pu[np.clip(cuadro + d, 0, len(pu) - 1)] for d in (-1, 0, 1)])
    unos = compases(vecinos.max(0), cfg["tiempos_por_compas"], cfg["prob_salto_compas"],
                    cfg["limite_evidencia"]) == 0
    c_beat = acuerdo(beats, picos_beat, 2)
    # Si otro beat del compás recibe tanta evidencia como el elegido, el "uno" es casi un sorteo
    n = cfg["tiempos_por_compas"]
    lugar = np.arange(len(beats)) - np.maximum.accumulate(np.where(unos, np.arange(len(beats)), -1))
    medias = [vecinos.max(0)[lugar == k].mean() if (lugar == k).any() else 0.0 for k in range(n)]
    claridad = 1 - 0.5 * min(1.0, max(medias[1:]) / max(medias[0], 1e-9))
    c_uno = min(acuerdo(beats[unos], picos_uno, 2), claridad)
    return beats, unos, c_beat, min(c_uno, c_beat)
