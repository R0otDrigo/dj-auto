"""Coloca un tramo de audio sobre una rejilla de beats nueva sin cambiar el tono."""

from __future__ import annotations

import atexit
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import parent_process

import numpy as np

FS = 44100
_UNION = int(0.012 * FS)      # fundido entre tramos
_CONTEXTO = int(0.25 * FS)    # audio extra para que el estirador arranque estable
_BUSCAR = int(0.003 * FS)     # ajuste fino para unir tramos en fase
_equipo: ProcessPoolExecutor | None = None


def _seguir_al_padre() -> None:
    """Si el programa se cierra de golpe, sus ayudantes también terminan."""
    threading.Thread(target=lambda: (parent_process().join(), os._exit(0)), daemon=True).start()


def _repartir(pedidos: list) -> list[np.ndarray]:
    global _equipo
    # Aunque sea un solo tramo: la librería congela a todo el proceso mientras estira, y con él la pausa y el volumen
    ayuda = _ayudantes() if any(p[1] is not None for p in pedidos) else None
    if ayuda:
        try:
            return list(ayuda.map(_estirar, pedidos))
        except BrokenProcessPool:  # murió un ayudante: se hace aquí mismo y la próxima vez se crean otros
            _equipo = None
    return [_estirar(p) for p in pedidos]


def _ayudantes() -> ProcessPoolExecutor | None:
    """Procesos que estiran a la vez: la librería usa un solo núcleo aunque se le den hilos. Se crean una sola vez."""
    global _equipo
    if _equipo is None:
        import psutil

        nucleos = len(psutil.Process().cpu_affinity())
        if nucleos < 3 or os.environ.get("DJ_AUTO_UN_PROCESO"):
            return None
        _equipo = ProcessPoolExecutor(min(8, max(1, nucleos // 3)), initializer=_seguir_al_padre)
        atexit.register(_equipo.shutdown, wait=False, cancel_futures=True)
    return _equipo


def _procesar(x: np.ndarray, razon: float, semitonos: float) -> np.ndarray:
    import python_stretch as ps

    s = ps.Signalsmith.Stretch()
    s.preset(x.shape[0], FS)
    s.setTimeFactor(razon)
    if semitonos:
        s.setTransposeSemitones(semitonos)
    return s.process(np.ascontiguousarray(x, dtype=np.float32))


def _recortar(x: np.ndarray, a: float, b: float, largo: int, extra: int, semitonos: float):
    """Prepara un tramo: el pedazo de audio que hace falta y lo que hay que hacerle."""
    razon = (b - a) / largo
    if abs(razon - 1) < 1e-4 and not semitonos:
        i = int(round(a))
        idx = np.arange(i, i + largo + extra)
        dentro = (idx >= 0) & (idx < x.shape[1])
        y = np.zeros((x.shape[0], len(idx)), np.float32)
        y[:, dentro] = x[:, idx[dentro]]
        return y, None, 0.0, 0, largo + extra
    ini, fin = int(a) - _CONTEXTO, int(b + extra * razon) + 2 * _CONTEXTO
    fuente = np.pad(x[:, max(0, ini): max(0, min(fin, x.shape[1]))],
                    ((0, 0), (max(0, -ini), max(0, fin - x.shape[1]))))
    return fuente, razon, semitonos, int(round((a - ini) / razon)), largo + extra


def _estirar(trabajo) -> np.ndarray:
    fuente, razon, semitonos, k, n = trabajo
    if razon is None:
        return fuente
    y = _procesar(fuente, razon, semitonos)[:, k: k + n]
    return np.pad(y, ((0, 0), (0, n - y.shape[1])))


def tramo(x: np.ndarray, a: float, b: float, largo: int, extra: int, semitonos: float = 0) -> np.ndarray:
    """Audio (canales, muestras) entre las muestras a y b, llevado a `largo`, más `extra` al final."""
    return _repartir([_recortar(x, a, b, largo, extra, semitonos)])[0]


def segmentar(origen: np.ndarray, destino: np.ndarray, error: float, corte: int = 0) -> list[tuple[int, int]]:
    """Agrupa beats mientras una sola velocidad los deje a menos de `error` muestras de su sitio."""
    cortes, i = [], 0
    while i < len(origen) - 1:
        j = i + 1
        for k in range(i + 2, len(origen)):
            if i < corte < k:  # aquí se obliga a empezar un tramo nuevo
                break
            recta = np.interp(origen[i: k + 1], [origen[i], origen[k]], [destino[i], destino[k]])
            if np.abs(recta - destino[i: k + 1]).max() > error:
                break
            j = k
        cortes.append((i, j))
        i = j
    return cortes


def deformar(x: np.ndarray, origen: np.ndarray, destino: np.ndarray, error_ms: float, semitonos: float = 0, corte: int = 0) -> np.ndarray:
    """x (canales, muestras). `origen` y `destino` son posiciones en muestras de los mismos beats.

    La salida empieza en destino[0] y termina en destino[-1].
    """
    destino = np.round(destino).astype(int)
    total = destino[-1] - destino[0]
    salida = np.zeros((x.shape[0], total + _UNION), np.float32)
    sube = np.sin(np.linspace(0, np.pi / 2, _UNION, dtype=np.float32)) ** 2
    partes = segmentar(origen, destino, error_ms * FS / 1000, corte)

    def pedido(par):
        """El tramo con un margen a cada lado, para poder correrlo sin estirarlo otra vez."""
        i, j = par
        largo = destino[j] - destino[i]
        r = (origen[j] - origen[i]) / largo
        return _recortar(x, origen[i] - _BUSCAR * r, origen[j] + _BUSCAR * r, largo + 2 * _BUSCAR, _UNION, semitonos)

    # Los tramos no dependen entre sí: se estiran a la vez
    pedidos = [pedido(p) for p in partes]
    listos = _repartir(pedidos)
    for n, ((i, j), ancho) in enumerate(zip(partes, listos)):
        largo, p, d = destino[j] - destino[i], destino[i] - destino[0], 0
        if n:
            previo = salida[:, p: p + _UNION] / np.maximum(1 - sube, 1e-3)  # deshace el fundido ya aplicado
            previo = np.where(1 - sube > 0.3, previo, 0).sum(0)
            suma = ancho[:, : _UNION + 2 * _BUSCAR].sum(0)
            pasos = np.arange(0, 2 * _BUSCAR + 1, 4)
            d = int(pasos[np.argmax([np.dot(previo, suma[k: k + _UNION]) for k in pasos])]) - _BUSCAR
        y = ancho[:, _BUSCAR + d: _BUSCAR + d + largo + _UNION].copy()
        if n:
            y[:, :_UNION] *= sube
        y[:, -_UNION:] *= 1 - sube
        salida[:, p: p + y.shape[1]] += y
    return salida[:, :total]
