"""Interfaz común de las técnicas y piezas para renderizar."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, sosfiltfilt

from dj_auto.huella.voz import en_frase
from dj_auto.motor.estirar import FS, deformar

BATERIA, BAJO, MELODIA, VOZ = range(4)


@dataclass
class Mezcla:
    """Resultado por separado, para poder medir cada canción dentro de la mezcla."""

    a: np.ndarray                 # (4, muestras, 2) con los volúmenes aplicados
    b: np.ndarray
    a_cruda: np.ndarray           # acompañamiento de A sin apagar, para medir los beats
    b_cruda: np.ndarray
    inicio: int                   # muestra donde empieza la transición
    entrada: int                  # muestra donde B queda sola o al frente
    fin: int
    beat: float                   # muestras por beat al llegar a la entrada
    juntas: tuple[int, int] | None = None      # tramo con los dos ritmos a la vez
    uniones: list[int] = field(default_factory=list)
    salto_intencional: bool = False
    notas: list[str] = field(default_factory=list)


class Tecnica(ABC):
    nombre: str
    descripcion: str
    # Beats entre el inicio de la transición y el momento en que B queda al frente
    largos: tuple[int, ...] = (0,)
    mezcla_larga = False          # suenan los dos ritmos juntos o B cambia de tempo

    @abstractmethod
    def requisitos(self, a: dict, b: dict, m, largo: int, reglas: dict) -> dict[str, np.ndarray]:
        """Máscaras (fragmentos de A, fragmentos de B) que deben cumplirse, con el nombre de cada regla."""

    @abstractmethod
    def factores(self, a: dict, b: dict, m, largo: int) -> dict[str, np.ndarray]:
        """Matrices de 0 a 1 para ritmo, armonia, frase, energia y voz."""

    @abstractmethod
    def render(self, a, b, i: int, j: int, largo: int, m, cfg: dict) -> Mezcla:
        """Mezcla con el inicio del fragmento i de A y del fragmento j de B."""


# --- Consultas sobre la huella ---

def beat_de(h: dict, k, mas: int = 0) -> np.ndarray:
    return np.minimum(h["frag"][k] + mas, len(h["tiempos"]) - 1)


def salida_limpia(h: dict, mas: int = 0) -> np.ndarray:
    """Por fragmento: True si a los `mas` beats de su inicio no hay una frase a medias."""
    k = beat_de(h, slice(None), mas)
    return ~en_frase(h["frases"], h["tiempos"][k])


def voz_media(h: dict, desde: int, hasta: int) -> np.ndarray:
    """Presencia de voz entre dos beats contados desde el inicio de cada fragmento."""
    s = np.concatenate([[0.0], np.cumsum(h["voz_beat"])])
    n = len(h["voz_beat"])
    x, y = np.clip(h["frag"] + desde, 0, n), np.clip(h["frag"] + hasta, 0, n)
    return (s[y] - s[x]) / np.maximum(1, y - x)


def cabe(h: dict, antes: int, despues: int) -> np.ndarray:
    return (h["frag"] >= antes) & (h["frag"] + despues < len(h["tiempos"]))


def compas_regular(h: dict, beats: int) -> np.ndarray:
    """True si la cuenta 1-2-3-4 no se rompe en los próximos `beats`."""
    u, k = h["unos"], h["frag"][:, None] + np.arange(0, beats + 1, 4)
    k = np.minimum(k, len(u) - 1)
    return u[k].all(1)


# --- Render ---

def muestras_beats(h: dict) -> np.ndarray:
    return h["tiempos"] * FS


def tramo_a(a, desde: float, largo: int) -> np.ndarray:
    """Copia de las capas de A desde una muestra, con silencio si se acaba."""
    x, i = a.capas, int(round(desde))
    y = np.zeros((4, largo, 2), np.float32)
    p, q = max(0, i), min(x.shape[1], i + largo)
    if q > p:
        y[:, p - i: q - i] = x[:, p:q]
    return y


def tramo_b(b, desde_beat: int, destino_ini: np.ndarray, total: int, cfg: dict) -> np.ndarray:
    """Capas de B con sus primeros beats sobre `destino_ini` y vuelta gradual a su tempo.

    `destino_ini` son posiciones de salida para los beats 0..n de B desde `desde_beat`.
    """
    orig = muestras_beats(b.huella)[desde_beat:]
    n, rampa = len(destino_ini) - 1, cfg["motor"]["rampa_beats"]
    destino = list(destino_ini[: len(orig)])
    paso_pedido = (destino_ini[-1] - destino_ini[0]) / n if n else None
    k = len(destino) - 1
    while k + 1 < len(orig) and destino[-1] < total + FS:
        propio = orig[k + 1] - orig[k]
        avance = 1.0 if not n else min(1.0, (k - n + 1) / rampa)
        destino.append(destino[-1] + (propio if not n else paso_pedido + (propio - paso_pedido) * avance))
        k += 1
    destino, orig = np.array(destino), orig[: len(destino)]
    x = b.capas.transpose(0, 2, 1).reshape(8, -1)
    y = deformar(x, orig, destino, cfg["motor"]["error_segmento_ms"])
    salida = np.zeros((8, total), np.float32)
    p = int(round(destino[0]))
    largo = min(total - p, y.shape[1])
    salida[:, p: p + largo] = y[:, :largo]
    return salida.reshape(4, 2, total).transpose(0, 2, 1)


def curva(total: int, puntos: list[tuple[float, float]]) -> np.ndarray:
    """Volumen por tramos rectos, con forma (muestras, 1)."""
    x, y = zip(*puntos)
    return np.interp(np.arange(total), x, y).astype(np.float32)[:, None]


def cambio(total: int, en: int, sube: bool, dura: int = int(0.008 * FS)) -> np.ndarray:
    """Interruptor sin clic: 0 a 1 o 1 a 0 terminando justo en la muestra `en`."""
    y = curva(total, [(en - dura, 0.0), (en, 1.0)])
    return y if sube else 1 - y


def sin_graves(x: np.ndarray, corte: float = 130) -> np.ndarray:
    """Quita graves sin desfasar los golpes."""
    return sosfiltfilt(butter(3, corte, "highpass", fs=FS, output="sos"), x, axis=0).astype(np.float32)


def igualar(a, b) -> float:
    """Volumen que deja a B tan fuerte como A."""
    return float(10 ** (np.clip(a.huella["lufs"] - b.huella["lufs"], -9, 9) / 20))


def preparar_salida(a, i: int, largo: int, cfg: dict) -> tuple[int, int, int, float, float]:
    """Total, inicio y entrada en muestras; muestra de A donde empieza todo; muestras por beat en la entrada."""
    h, m = a.huella, cfg["motor"]
    beats = muestras_beats(h)
    k = int(h["frag"][i])
    previo = max(0, k - m["antes_beats"])
    paso = float(np.mean(np.diff(beats[max(0, k + largo - 8): k + largo + 1])))
    origen = beats[previo]
    inicio, entrada = int(round(beats[k] - origen)), int(round(beats[k + largo] - origen))
    total = entrada + int((m["despues_beats"]) * paso)
    return total, inicio, entrada, origen, paso
