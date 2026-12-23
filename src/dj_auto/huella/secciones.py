"""Secciones por cambios y repetición, con código propio. Es una estimación con confianza."""

from __future__ import annotations

import numpy as np


def bordes(rasgos: np.ndarray, medio: int = 4, minimo: int = 4) -> tuple[np.ndarray, np.ndarray]:
    """Compases donde la música cambia: picos de novedad en la matriz de autosimilitud."""
    n = len(rasgos)
    if n < 2 * medio + 2:
        return np.array([0, n]), np.zeros(n)
    x = rasgos / (np.linalg.norm(rasgos, axis=1, keepdims=True) + 1e-9)
    s = np.pad(x @ x.T, medio, mode="edge")
    eje = np.arange(-medio, medio) + 0.5
    nucleo = np.sign(np.outer(eje, eje)) * np.exp(-(eje[:, None] ** 2 + eje[None] ** 2) / (medio ** 2))
    novedad = np.array([(s[i: i + 2 * medio, i: i + 2 * medio] * nucleo).sum() for i in range(n)])
    novedad = np.maximum(0, novedad)
    limite = novedad.mean() + 0.3 * novedad.std()
    elegidos: list[int] = []
    for i in np.argsort(-novedad):
        if novedad[i] < limite:
            break
        if minimo <= i <= n - minimo and all(abs(i - e) >= minimo for e in elegidos):
            elegidos.append(int(i))
    return np.array([0, *sorted(elegidos), n]), novedad / (novedad.max() + 1e-9)


def nombrar(limites: np.ndarray, rasgos: np.ndarray, energia_db: np.ndarray, voz: np.ndarray) -> list[dict]:
    """Coro: tramo cantado que se repite y suena más fuerte. El resto sale por voz y posición."""
    tramos = [(int(a), int(b)) for a, b in zip(limites[:-1], limites[1:])]
    medias = np.array([rasgos[a:b].mean(0) for a, b in tramos])
    medias /= np.linalg.norm(medias, axis=1, keepdims=True) + 1e-9
    parecido = medias @ medias.T
    e = np.array([energia_db[a:b].mean() for a, b in tramos])
    v = np.array([voz[a:b].mean() for a, b in tramos])
    repite = (parecido > 0.9).sum(1) - 1
    puntos = np.where(v > 0.4, (e - e.mean()) / (e.std() + 1e-6) + 0.6 * np.minimum(repite, 3), -9)
    orden = np.sort(puntos)[::-1]
    lider = int(np.argmax(puntos))
    margen = float(np.clip((orden[0] - np.median(puntos[puntos > -9])) / 2, 0, 1)) if (puntos > -9).any() else 0.0
    salida = []
    for k, (a, b) in enumerate(tramos):
        if k == 0 and v[k] < 0.5:
            nombre, c = "intro", 0.8
        elif k == len(tramos) - 1:
            nombre, c = "final", 0.8
        elif v[k] < 0.25:
            nombre, c = "instrumental", 0.8
        elif puntos[lider] > -9 and (k == lider or (parecido[k, lider] > 0.9 and puntos[k] > orden[0] - 1.2)):
            nombre, c = "coro", 0.3 + 0.5 * margen
        elif repite[k] == 0 and k > len(tramos) // 2:
            nombre, c = "puente", 0.4
        else:
            nombre, c = "verso", 0.5
        salida.append({"desde": a, "hasta": b, "nombre": nombre, "confianza": round(c, 2)})
    return salida
