"""Compatibilidad entre todos los fragmentos de A (filas) y de B (columnas). Todo es vectorizado."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Matriz:
    ritmo: np.ndarray
    tempo: np.ndarray            # cambio relativo que necesita B para seguir a A
    armonia: np.ndarray
    armonia_voz: np.ndarray      # voz de A sobre el acompañamiento de B
    semitonos: np.ndarray        # transposición de la voz de A que da ese valor
    frase: np.ndarray
    energia: np.ndarray
    voz: np.ndarray              # 1 si las voces no se pisan
    permitido: np.ndarray        # zonas donde se puede salir de A y entrar a B
    extra: dict = field(default_factory=dict)


def _normal(x: np.ndarray, centrar: bool = True) -> np.ndarray:
    y = x - x.mean(-1, keepdims=True) if centrar else x
    return y / (np.linalg.norm(y, axis=-1, keepdims=True) + 1e-9)


def _parecido_tonal(a, b) -> float:
    """1 si comparten tono o relativo, 0,8 si son vecinos en el círculo de quintas."""
    rueda = lambda t: ((t[0] if t[1] else t[0] + 3) * 7) % 12
    d = abs(rueda(a) - rueda(b)) % 12
    return {0: 1.0, 1: 0.8, 2: 0.5}.get(min(d, 12 - d), 0.15)


def _posicion(h: dict) -> np.ndarray:
    """Qué tan natural es cortar al inicio de cada fragmento, por su lugar en la sección."""
    k = h["en_seccion"][h["frag_compas"]]
    return np.where(k == 0, 1.0, np.where(k % 8 == 0, 0.9, np.where(k % 4 == 0, 0.75, np.where(k % 2 == 0, 0.45, 0.2))))


def comparar(a: dict, b: dict, cfg: dict) -> Matriz:
    nA, nB = len(a["frag"]), len(b["frag"])
    pa, pb = (x["f_patron"].reshape(len(x["frag"]), -1) for x in (a, b))
    patron = np.clip(_normal(pa) @ _normal(pb).T, 0, 1)
    tempo = a["f_bpm"][:, None] / b["f_bpm"][None] - 1
    ritmo = 0.6 * patron + 0.4 * np.exp(-((tempo / 0.05) ** 2))

    croma = np.clip(_normal(a["f_croma"]) @ _normal(b["f_croma"]).T, 0, 1)
    armonia = 0.6 * croma + 0.4 * _parecido_tonal(a["tono"], b["tono"])
    giros = np.arange(-cfg["reglas"]["semitonos_max"], cfg["reglas"]["semitonos_max"] + 1)
    voces = np.stack([np.clip(_normal(np.roll(a["f_croma_voz"], s, 1)) @ _normal(b["f_croma"]).T, 0, 1) for s in giros])
    # La transposición es una sola para todo el pasaje, así que se decide por la canción completa
    tonal = np.array([_parecido_tonal(((a["tono"][0] + s) % 12, a["tono"][1]), b["tono"]) for s in giros])
    puntos = 0.4 * voces + 0.6 * tonal[:, None, None] - 0.06 * np.abs(giros)[:, None, None]
    mejor = puntos.argmax(0)

    igual = a["lufs"] - b["lufs"]
    salto = (b["f_energia"][None] + igual) - a["f_energia"][:, None]
    brillo = np.log2(b["f_brillo"][None] / a["f_brillo"][:, None])
    energia = np.exp(-((np.where(salto > 0, salto * 0.7, salto) / 4) ** 2)) * np.exp(-(brillo ** 2))

    idx = lambda h: h["voz_pasos"][h["frag"][:, None] * 4 + np.arange(32)]
    voz = 1 - np.minimum(1, (idx(a) @ idx(b).T) / 32)

    m = cfg["motor"]
    ta, tb = a["tiempos"][a["frag"]], b["tiempos"][b["frag"]]
    fa = (ta >= m["salida_a"][0] * a["duracion"]) & (ta <= m["salida_a"][1] * a["duracion"])
    fb = (tb >= m["entrada_b"][0] * b["duracion"]) & (tb <= m["entrada_b"][1] * b["duracion"]) & (b["duracion"] - tb >= m["resto_b_s"])
    return Matriz(
        ritmo=ritmo, tempo=tempo, armonia=armonia,
        armonia_voz=np.clip(np.take_along_axis(puntos, mejor[None], 0)[0], 0, 1), semitonos=giros[mejor],
        frase=0.5 * _posicion(a)[:, None] + 0.5 * _posicion(b)[None], energia=energia, voz=voz,
        extra={"frase_a": _posicion(a), "frase_b": _posicion(b)},
        permitido=fa[:, None] & fb[None] & np.ones((nA, nB), bool),
    )


def ambiente(a: dict, b: dict, sale: int, entra: int) -> np.ndarray:
    """De 0 a 1: cuánto sigue el movimiento que se está bailando. 16 beats de A antes de salir contra 32 de B al quedar al frente.

    Mira el golpe de la batería, el dibujo del ritmo, la fuerza y la cantidad de golpes. Caer pesa más que subir.
    """
    def media(x: np.ndarray, desde: np.ndarray, hasta: np.ndarray) -> np.ndarray:
        s = np.concatenate([np.zeros((1, x.shape[1])), np.cumsum(x, 0)])
        p, q = np.clip(desde, 0, len(x) - 1), np.clip(hasta, 1, len(x))
        return (s[q] - s[p]) / np.maximum(1, q - p)[:, None]

    def cerca(h: dict, beat: np.ndarray, x: np.ndarray, mas: int, cuantos: int) -> np.ndarray:
        k = np.searchsorted(h["frag"], beat) + mas
        return np.mean([x[np.clip(k + n, 0, len(x) - 1)] for n in range(cuantos)], 0)

    ka, kb, igual = a["frag"] + sale, b["frag"] + entra, float(np.clip(a["lufs"] - b["lufs"], -9, 9))
    golpe = lambda h, x: 10 * np.log10(media(10 ** (h["db"][:, :1] / 10), *x)[:, 0] + 1e-9)
    bat = golpe(b, (kb, kb + 32))[None] + igual - golpe(a, (ka - 16, ka))[:, None]
    fuerza = media(b["energia"][:, None], kb, kb + 32)[:, 0][None] + igual - media(a["energia"][:, None], ka - 16, ka)[:, 0][:, None]
    patron = lambda h: h["f_patron"].reshape(len(h["frag"]), -1)
    dibujo = np.clip(_normal(cerca(a, ka, patron(a), -2, 2)) @ _normal(cerca(b, kb, patron(b), 0, 4)).T, 0, 1)
    golpes = cerca(b, kb, b["f_densidad"], 0, 4)[None] - cerca(a, ka, a["f_densidad"], -2, 2)[:, None]
    campana = lambda x, baja, sube: np.exp(-((np.where(x < 0, x / baja, x / sube)) ** 2))
    return 0.3 * campana(bat, 6, 4) + 0.3 * dibujo + 0.25 * campana(fuerza, 3, 5) + 0.15 * campana(golpes, 0.15, 0.25)


def zonas(puntos: np.ndarray, compas_a: np.ndarray, compas_b: np.ndarray, cuantas: int, distancia: int) -> list[tuple[int, int]]:
    """Mejores uniones en zonas distintas: tras elegir una, descarta sus vecinas."""
    p, salida = puntos.copy(), []
    while len(salida) < cuantas:
        i, j = np.unravel_index(int(p.argmax()), p.shape)
        if not np.isfinite(p[i, j]):
            break
        salida.append((int(i), int(j)))
        p[np.ix_(np.abs(compas_a - compas_a[i]) < distancia, np.abs(compas_b - compas_b[j]) < distancia)] = -np.inf
    return salida
