"""Correcciones a mano. Se guardan aparte y se aplican sobre el análisis automático."""

from __future__ import annotations

import numpy as np


def _contar(n: int, inicio: int, compas: int) -> np.ndarray:
    return (np.arange(n) - inicio) % compas == 0


def _primer_uno(unos: np.ndarray) -> int:
    indices = np.flatnonzero(unos)
    return int(indices[0]) if len(indices) else 0


def rejilla_desde_toques(toques: list[float], duracion: float) -> np.ndarray:
    """Convierte golpes de la persona en una rejilla de tempo constante."""
    t = np.sort(np.asarray(toques, dtype=float))
    if len(t) < 8:
        raise ValueError("Marca al menos 8 beats seguidos")
    paso = np.median(np.diff(t))
    if not 0.2 <= paso <= 2:
        raise ValueError("Los toques no tienen un ritmo reconocible")
    numero = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(np.diff(t) / paso)))])
    paso, origen = np.polyfit(numero, t, 1)
    return np.arange(origen % paso, duracion, paso)


def aplicar(tiempos, unos, operaciones: list[dict], compas: int = 4, duracion: float | None = None):
    """Devuelve copias corregidas de tiempos y primeros tiempos."""
    t, u = np.array(tiempos, dtype=float), np.array(unos, dtype=bool)
    for op in operaciones:
        tipo = op["tipo"]
        if tipo == "toques":
            t = rejilla_desde_toques(op["tiempos"], duracion or float(t[-1]))
            u = _contar(len(t), int(np.argmin(np.abs(t - min(op["tiempos"])))), compas)
            continue
        if len(t) == 0:
            raise ValueError("No hay beats: márcalos primero con toques")
        if tipo == "desfase":
            t = t + float(op["ms"]) / 1000
            u, t = u[t >= 0], t[t >= 0]
        elif tipo == "uno":
            k = int(np.argmin(np.abs(t - float(op["t"]))))
            nuevo = _contar(len(t), k, compas)
            u = np.where(np.arange(len(t)) >= k, nuevo, u) if op.get("solo_desde") else nuevo
        elif tipo == "mover_uno":
            # Se desplaza la cuenta completa para respetar los compases irregulares
            paso, lugares = int(op["beats"]), np.flatnonzero(u)
            if len(lugares):
                inicio, fin = lugares[0] + paso, lugares[-1] + paso
                lugares = np.r_[np.arange(inicio, -1, -compas), lugares + paso, np.arange(fin, len(u), compas)]
            u = np.isin(np.arange(len(t)), lugares)
        elif tipo == "mitad":
            k = _primer_uno(u)
            t = t[k % 2:: 2]
            u = _contar(len(t), k // 2, compas)
        elif tipo == "doble":
            k = _primer_uno(u) * 2
            medios = (t[:-1] + t[1:]) / 2
            t = np.sort(np.concatenate([t, medios]))
            u = _contar(len(t), k, compas)
        else:
            raise ValueError(f"Corrección desconocida: {tipo}")
    return t, u
