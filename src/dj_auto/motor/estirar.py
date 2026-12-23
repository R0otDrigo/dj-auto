"""Coloca un tramo de audio sobre una rejilla de beats nueva sin cambiar el tono."""

from __future__ import annotations

import numpy as np

FS = 44100
_UNION = int(0.012 * FS)      # fundido entre tramos
_CONTEXTO = int(0.25 * FS)    # audio extra para que el estirador arranque estable
_BUSCAR = int(0.003 * FS)     # ajuste fino para unir tramos en fase


def _procesar(x: np.ndarray, razon: float, semitonos: float) -> np.ndarray:
    import python_stretch as ps

    s = ps.Signalsmith.Stretch()
    s.preset(x.shape[0], FS)
    s.setTimeFactor(razon)
    if semitonos:
        s.setTransposeSemitones(semitonos)
    return s.process(np.ascontiguousarray(x, dtype=np.float32))


def tramo(x: np.ndarray, a: float, b: float, largo: int, extra: int, semitonos: float = 0) -> np.ndarray:
    """Audio (canales, muestras) entre las muestras a y b, llevado a `largo`, más `extra` al final."""
    razon = (b - a) / largo
    if abs(razon - 1) < 1e-4 and not semitonos:
        i = int(round(a))
        idx = np.arange(i, i + largo + extra)
        dentro = (idx >= 0) & (idx < x.shape[1])
        y = np.zeros((x.shape[0], len(idx)), np.float32)
        y[:, dentro] = x[:, idx[dentro]]
        return y
    ini, fin = int(a) - _CONTEXTO, int(b + extra * razon) + 2 * _CONTEXTO
    fuente = np.pad(x[:, max(0, ini): max(0, min(fin, x.shape[1]))],
                    ((0, 0), (max(0, -ini), max(0, fin - x.shape[1]))))
    y = _procesar(fuente, razon, semitonos)
    k = int(round((a - ini) / razon))
    y = y[:, k: k + largo + extra]
    return np.pad(y, ((0, 0), (0, largo + extra - y.shape[1])))


def segmentar(origen: np.ndarray, destino: np.ndarray, error: float) -> list[tuple[int, int]]:
    """Agrupa beats mientras una sola velocidad los deje a menos de `error` muestras de su sitio."""
    cortes, i = [], 0
    while i < len(origen) - 1:
        j = i + 1
        for k in range(i + 2, len(origen)):
            recta = np.interp(origen[i: k + 1], [origen[i], origen[k]], [destino[i], destino[k]])
            if np.abs(recta - destino[i: k + 1]).max() > error:
                break
            j = k
        cortes.append((i, j))
        i = j
    return cortes


def deformar(x: np.ndarray, origen: np.ndarray, destino: np.ndarray, error_ms: float, semitonos: float = 0) -> np.ndarray:
    """x (canales, muestras). `origen` y `destino` son posiciones en muestras de los mismos beats.

    La salida empieza en destino[0] y termina en destino[-1].
    """
    destino = np.round(destino).astype(int)
    total = destino[-1] - destino[0]
    salida = np.zeros((x.shape[0], total + _UNION), np.float32)
    sube = np.sin(np.linspace(0, np.pi / 2, _UNION, dtype=np.float32)) ** 2
    for n, (i, j) in enumerate(segmentar(origen, destino, error_ms * FS / 1000)):
        largo, p = destino[j] - destino[i], destino[i] - destino[0]
        y = tramo(x, origen[i], origen[j], largo, _UNION, semitonos)
        if n:
            previo = salida[:, p: p + _UNION] / np.maximum(1 - sube, 1e-3)  # deshace el fundido ya aplicado
            previo = np.where(1 - sube > 0.3, previo, 0).sum(0)
            mejor, puntos = 0, -np.inf
            for d in range(-_BUSCAR, _BUSCAR + 1, 4):
                c = float(np.dot(previo, np.roll(y[:, :_UNION + _BUSCAR].sum(0), d)[:_UNION]))
                if c > puntos:
                    mejor, puntos = d, c
            if mejor:
                y = tramo(x, origen[i] - mejor * (origen[j] - origen[i]) / largo,
                          origen[j] - mejor * (origen[j] - origen[i]) / largo, largo, _UNION, semitonos)
            y[:, :_UNION] *= sube
        y[:, -_UNION:] *= 1 - sube
        salida[:, p: p + y.shape[1]] += y
    return salida[:, :total]
