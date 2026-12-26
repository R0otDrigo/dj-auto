"""Interfaz común de las técnicas y piezas para renderizar."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, sosfiltfilt

from dj_auto.huella import voz as v
from dj_auto.huella.voz import en_frase
from dj_auto.motor.estirar import FS, deformar

BATERIA, BAJO, MELODIA, VOZ = range(4)
MUDO_S = 6.0                # segundos sin nadie cantando que no molestan; con más, la unión pierde puntos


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
    receta: dict = field(default_factory=dict)  # lo que inventó el motor, para aprender después de los votos
    ritmo_en: int | None = None                 # muestra donde un ritmo releva al otro, si no es la entrada
    a_golpes: np.ndarray | None = None          # batería de cada canción sin apagar, para medir el ritmo
    a_voz: np.ndarray | None = None             # voz de cada canción sin apagar: para saber si se cortó una frase
    b_voz: np.ndarray | None = None
    b_golpes: np.ndarray | None = None
    estirado: float = 0.0                       # cambio de tempo más grande de las dos en el puente, medido en 8 beats
    colocada: "Entrada | None" = None           # dónde quedó cada beat de B


class Tecnica(ABC):
    nombre: str
    descripcion: str
    # Beats entre el inicio de la transición y el momento en que B queda al frente
    largos: tuple[int, ...] = (0,)
    funde = False                 # los instrumentos se relevan uno por uno sobre una base que no se corta
    mezcla_larga = False          # suenan los dos ritmos juntos o B cambia de tempo

    def cruce(self, largo: int) -> tuple[int, int]:
        """Beats desde el inicio del fragmento hasta que A deja el frente y hasta que B lo toma."""
        return 0, 0

    def suelta_a(self, largo: int) -> tuple[int, ...]:
        """Beats del puente en que A pierde algo importante: ninguno debe caer dentro de su coro."""
        return self.cruce(largo)[:1]

    @abstractmethod
    def requisitos(self, a: dict, b: dict, m, largo: int, reglas: dict) -> dict[str, np.ndarray]:
        """Máscaras (fragmentos de A, fragmentos de B) que deben cumplirse, con el nombre de cada regla."""

    @abstractmethod
    def factores(self, a: dict, b: dict, m, largo: int) -> dict[str, np.ndarray]:
        """Matrices de 0 a 1 para ritmo, armonia, frase, energia y voz."""

    def viable(self, a, b, i: int, j: int, largo: int, cfg: dict) -> bool:
        """Última revisión barata antes de gastar tiempo en el audio."""
        return True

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


def salida_posible(h: dict, mas: int = 0, arranque: float = 2.5) -> np.ndarray:
    """Como `salida_limpia`, pero acepta que la frase siguiente apenas haya arrancado: ese arranque se calla."""
    k = beat_de(h, slice(None), mas)
    x = h["tiempos"][k]
    beat = 60 / h["bpm"]
    f = h["frases"]
    if len(f) == 0:
        return np.ones(len(k), bool)
    dentro = (f[None, :, 0] + 0.06 < x[:, None]) & (x[:, None] < f[None, :, 1] - 0.06)
    larga = x[:, None] - f[None, :, 0] > arranque * beat
    return ~(dentro & larga).any(1)


def callar_arranque(a, ya: np.ndarray, en: int, origen: float, beat: float, cfg: dict) -> None:
    """Si A empezó una frase justo antes de `en`, donde deja de cantar, esa frase no suena."""
    x = (en + origen) / FS
    for p, q in a.huella["frases"]:
        if p + 0.06 < x < q - 0.06 and x - p <= (cfg["motor"]["arranque_beats"] + 0.1) * beat / FS:
            ya[VOZ] *= cambio(ya.shape[1], int(p * FS - origen), False, int(0.03 * FS))


def voz_media(h: dict, desde: int, hasta: int) -> np.ndarray:
    """Presencia de voz entre dos beats contados desde el inicio de cada fragmento."""
    s = np.concatenate([[0.0], np.cumsum(h["voz_beat"])])
    n = len(h["voz_beat"])
    x, y = np.clip(h["frag"] + desde, 0, n), np.clip(h["frag"] + hasta, 0, n)
    return (s[y] - s[x]) / np.maximum(1, y - x)


def sin_cantante(a: dict, b: dict, largo: int, base: float) -> np.ndarray:
    """Segundos que pasarían sin que nadie cante, por cada salida de A y entrada de B. `base`: parte del puente donde A aún puede cantar."""
    if not len(a["frases"]) or not len(b["frases"]):
        return np.full((len(a["frag"]), len(b["frag"])), MUDO_S)     # en lo instrumental no falta nadie
    en_beats = lambda h, x: np.interp(x, h["tiempos"], np.arange(len(h["tiempos"])))
    fines, inicios = en_beats(a, a["frases"][:, 1]), np.r_[en_beats(b, b["frases"][:, 0]), np.inf]
    ka, kb = a["frag"].astype(float), b["frag"].astype(float)
    n = np.searchsorted(fines, ka + base * largo, side="right") - 1
    calla = np.where(n >= 0, np.maximum(0, fines[np.maximum(n, 0)] - ka), 0.0)
    # Si B no tiene música antes de su entrada, su voz espera a quedar al frente
    desde = np.where(kb >= largo, kb - largo, kb - 2)[None] + np.where(kb >= largo, 1.0, 0.0)[None] * np.maximum(calla, largo / 4)[:, None]
    canta = np.minimum(inicios[np.searchsorted(inicios, desde - 0.25)] - (kb[None] - largo), largo + 64)
    return np.maximum(0, canta - calla[:, None]) * 60 / a["bpm"]


def voz_seguida(a: dict, b: dict, largo: int, base: float) -> np.ndarray:
    """Factor de la voz: B entra al inicio de una frase y el rato sin cantante es corto."""
    entrada = np.where(salida_limpia(b), 1.0, 0.5)[None]
    return 0.2 + 0.8 * entrada * np.exp(-np.maximum(0, sin_cantante(a, b, largo, base) - MUDO_S) / 12)


def cabe(h: dict, antes: int, despues: int) -> np.ndarray:
    return (h["frag"] >= antes) & (h["frag"] + despues < len(h["tiempos"]))


def compas_regular(h: dict, beats: int) -> np.ndarray:
    """True si la cuenta 1-2-3-4 no se rompe en los próximos `beats`."""
    u, k = h["unos"], h["frag"][:, None] + np.arange(0, beats + 1, 4)
    k = np.minimum(k, len(u) - 1)
    return u[k].all(1)


def valor_relevo(a: dict, b: dict, entra_a: int, entra_b: int, beats: int = 16) -> np.ndarray:
    """De 0 a 1: cuánto puede cantar B antes de `entra` si A calla al terminar una frase."""
    def filas(h, mas):
        return h["frag"][:, None] + mas - beats + np.arange(beats)

    ka, kb = filas(a, entra_a), filas(b, entra_b)
    ta, tb = a["tiempos"], b["tiempos"]
    libre = ~en_frase(a["frases"], ta[np.clip(ka, 0, len(ta) - 1)].ravel()).reshape(ka.shape) & (ka >= 0)
    # Voz de B en frases que empiezan desde cada beat en adelante
    canta = np.where(kb >= 0, b["voz_beat"][np.clip(kb, 0, len(tb) - 1)], 0)
    if len(b["frases"]) == 0:
        return np.zeros((len(ka), len(kb)))
    n = np.searchsorted(b["frases"][:, 0], tb[np.clip(kb, 0, len(tb) - 1)] - 0.1)
    empieza = np.where(n < len(b["frases"]), b["frases"][np.minimum(n, len(b["frases"]) - 1), 0], np.inf)
    inicio = np.searchsorted(tb, empieza.ravel(), side="right").reshape(kb.shape) - 1 - kb[:, :1]
    resto = np.concatenate([np.cumsum(canta[:, ::-1], 1)[:, ::-1], np.zeros((len(kb), 1))], 1)
    canta_desde = np.take_along_axis(resto, np.clip(inicio, 0, beats), 1)
    mejor = np.zeros((len(ka), len(kb)))
    for s in range(beats):
        mejor = np.maximum(mejor, libre[:, s, None] * canta_desde[None, :, s])
    return np.minimum(1, mejor / (beats / 2))  # medio pasaje cantado ya basta para reconocerla


# --- Render ---

def muestras_beats(h: dict) -> np.ndarray:
    return h["tiempos"] * FS


def seguir_golpes(c, vecinos: int = 2) -> np.ndarray:
    """Tiempos de los beats llevados al golpe real de la batería, en segundos. Sirve en música tocada en vivo, que se mueve de un beat a otro."""
    ms, t = FS // 1000, c.huella["tiempos"]
    x = c.capas[BATERIA].mean(1)
    x = (x[: len(x) // ms * ms].reshape(-1, ms) ** 2).mean(1)
    suma, piso, n = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)]), 0.02 * x.mean() + 1e-12, 12
    i, sube = np.arange(n, len(x) - n), np.zeros(len(x))
    sube[i] = np.log((suma[i + n] - suma[i]) / n + piso) - np.log((suma[i] - suma[i - n]) / n + piso)
    k = np.round(t * FS / ms).astype(int)
    dentro = (k > 50) & (k < len(x) - 50)
    trozos = sube[np.clip(k, 50, len(x) - 51)[:, None] + np.arange(-40, 41)]
    d = np.where(dentro & (trozos.max(1) > np.percentile(trozos.max(1), 35)), trozos.argmax(1) - 40.0, np.nan) * ms / FS
    cerca = [d[max(0, j - vecinos): j + vecinos + 1] for j in range(len(d))]
    return t + np.array([np.nanmedian(y) if np.isfinite(y).any() else 0.0 for y in cerca])


def tramo_a(a, desde: float, largo: int) -> np.ndarray:
    """Copia de las capas de A desde una muestra, con silencio si se acaba."""
    x, i = a.capas, int(round(desde))
    y = np.zeros((4, largo, 2), np.float32)
    p, q = max(0, i), min(x.shape[1], i + largo)
    if q > p:
        y[:, p - i: q - i] = x[:, p:q]
    return y


def tramo_b(b, desde_beat: int, destino_ini: np.ndarray, total: int, cfg: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Capas de B con sus primeros beats sobre `destino_ini` y vuelta gradual a su tempo.

    `destino_ini` son posiciones de salida para los beats 0..n de B desde `desde_beat`.
    Devuelve también la posición de cada beat en la salida y en la canción original.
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
    # Solo el pedazo necesario: copiar la canción entera cuesta más que mezclarla
    corte = max(0, int(orig[0]) - FS)
    x = b.capas[:, corte: int(orig[-1]) + 2 * FS].transpose(0, 2, 1).reshape(8, -1)
    y = deformar(x, orig - corte, destino, cfg["motor"]["error_segmento_ms"])
    salida = np.zeros((8, total), np.float32)
    p = int(round(destino[0]))
    largo = min(total - p, y.shape[1])
    salida[:, p: p + largo] = y[:, :largo]
    return salida.reshape(4, 2, total).transpose(0, 2, 1), destino, orig


def curva(total: int, puntos: list[tuple[float, float]]) -> np.ndarray:
    """Volumen por tramos rectos, con forma (muestras, 1)."""
    x, y = zip(*puntos)
    # Casi todo es constante: solo se calcula de verdad donde el volumen se mueve
    salida, k = np.empty(total, np.float32), int(np.clip(np.ceil(x[0]), 0, total))
    salida[:k] = y[0]
    for x0, x1, y0, y1 in zip(x, x[1:], y, y[1:]):
        q = int(np.clip(np.ceil(x1), k, total))
        if q > k:
            salida[k:q] = y0 if y0 == y1 else y0 + (np.arange(k, q) - x0) * ((y1 - y0) / (x1 - x0))
            k = q
    salida[k:] = y[-1]
    return salida[:, None]


def cambio(total: int, en: int, sube: bool, dura: int = int(0.008 * FS)) -> np.ndarray:
    """Interruptor sin clic: 0 a 1 o 1 a 0 terminando justo en la muestra `en`."""
    y = curva(total, [(en - dura, 0.0), (en, 1.0)])
    return y if sube else 1 - y


def sin_graves(x: np.ndarray, corte: float = 130) -> np.ndarray:
    """Quita graves sin desfasar los golpes."""
    return sosfiltfilt(butter(3, corte, "highpass", fs=FS, output="sos"), x, axis=0).astype(np.float32)


def ceder_graves(x: np.ndarray, si: np.ndarray, no: np.ndarray, desde: int, hasta: int, corte: float = 130) -> np.ndarray:
    """`x` completa donde manda `si` y sin graves donde manda `no`. Solo filtra entre `desde` y `hasta`: fuera de ahí `no` no suena."""
    y, borde = x * si, FS // 2
    toca = np.flatnonzero(no[max(0, desde): max(0, hasta), 0] > 0)
    if len(toca):
        p, q = max(0, desde) + int(toca[0]), max(0, desde) + int(toca[-1]) + 1
        i = max(0, p - borde)
        y[p:q] += sin_graves(x[i: q + borde], corte)[p - i: q - i] * no[p:q]
    return y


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


@dataclass
class Entrada:
    """B colocada sobre la rejilla de A, con su anticipo."""

    cruda: np.ndarray      # capas de B igualadas de volumen, sin automatizar
    desde: int             # muestra donde empieza a oírse
    beats: int             # beats de anticipo; 0 si no se puede hacer
    destino: np.ndarray    # muestra de salida de cada beat de B
    origen: np.ndarray     # muestra de esos beats en la canción B
    canta: float = 0.0     # beats que la voz de B suena antes de entrar


def beats_anticipo(a, b, i: int, j: int, k: int, m, cfg: dict) -> int:
    """Beats de anticipo posibles antes del beat `k` de A, o 0 si no conviene."""
    kb = int(b.huella["frag"][j])
    if not (a.confiable and b.confiable) or abs(m.tempo[i, j]) > cfg["reglas"]["tempo_max"]:
        return 0
    n = min(cfg["motor"]["anticipo_beats"], kb, k) // 4 * 4
    while n and not (a.huella["unos"][k - n: k + 1: 4].all() and b.huella["unos"][kb - n: kb + 1: 4].all()):
        n -= 4
    return n


def hay_anticipo(a, b, i: int, j: int, cfg: dict) -> bool:
    """True si B puede asomarse al menos 8 beats antes de entrar."""
    from types import SimpleNamespace

    tempo = np.full((i + 1, j + 1), a.huella["f_bpm"][i] / b.huella["f_bpm"][j] - 1)
    return beats_anticipo(a, b, i, j, int(a.huella["frag"][i]), SimpleNamespace(tempo=tempo), cfg) >= 8


def colocar_b(a, b, i: int, j: int, k: int, juntas: int, origen: float, total: int, m, cfg: dict,
              rejilla: np.ndarray | None = None) -> Entrada:
    """Pone el fragmento j de B en el beat `k` de A. Siguen el mismo tempo durante `juntas` beats más.

    `rejilla`: posiciones ya calculadas, cuando A también cambia de tempo.
    """
    kb = int(b.huella["frag"][j])
    if rejilla is None:
        n = beats_anticipo(a, b, i, j, k, m, cfg)
        rejilla = muestras_beats(a.huella)[k - n: k + juntas + 1] - origen
    else:
        n = len(rejilla) - 1 - juntas
    x, destino, orig = tramo_b(b, kb - n, rejilla, total, cfg)
    x *= igualar(a, b)
    if n:
        # Si el anticipo abre a mitad de una frase cantada, ese resto se calla: B empieza en su frase siguiente
        tb = b.huella["tiempos"][kb - n: kb + 1]
        for p, q in b.huella["frases"]:
            if p + 0.03 < tb[0] < q:
                fin = int(np.interp(q + 0.03, tb, rejilla[: n + 1]))
                x[VOZ] *= cambio(total, fin, True)
    return Entrada(x, int(round(rejilla[0])), n, destino, orig)


def voz_en_huecos(a, b, voz_a: np.ndarray, voz_b: np.ndarray, desde: int, hasta: int, beat: float, cfg: dict) -> np.ndarray:
    """Volumen para la voz de B: entre `desde` y `hasta` solo pasan frases enteras que no pisan a A."""
    total, h, paso = len(voz_b), cfg["huella"], int(v.CUADRO_S * FS)
    g = curva(total, [(hasta - int(0.008 * FS), 0.0), (hasta, 1.0)])
    if b.huella["voz_umbral"] >= 0 or hasta <= desde:
        return g
    canta_a = v.limpiar(v.nivel_db(voz_a, FS) > a.huella["voz_umbral"], h) if a.huella["voz_umbral"] < 0 else np.zeros(total // paso + 1, bool)
    canta_b = v.limpiar(v.nivel_db(voz_b, FS) > b.huella["voz_umbral"] + 20 * np.log10(igualar(a, b)), h)
    borde = int(0.03 * FS)
    for x, y in v.frases(canta_b, h):
        p, q = int(x * FS), int(y * FS)
        if q <= desde or p >= hasta:
            continue
        choque = canta_a[p // paso: q // paso + 1].sum() * paso
        if p >= desde - borde and choque <= 0.25 * beat:
            g = np.maximum(g, curva(total, [(p - 2 * borde, 0), (p - borde, 1), (q + borde, 1), (q + 3 * borde, 0)]))
        elif hasta < q <= hasta + 2 * beat:
            g *= cambio(total, q + borde, True)  # solo quedaría la cola de una frase: se calla entera
    return g


def relevo(a, b, voz_a: np.ndarray, voz_b: np.ndarray, desde: int, hasta: int, beat: float, cfg: dict):
    """Cambio de cantante antes de `hasta`: A calla al terminar una frase y B empieza una suya.

    Devuelve los volúmenes de las dos voces y los beats que canta B. Si no hay buen lugar, A sigue hasta el final.
    """
    total, h, mc = len(voz_b), cfg["huella"], cfg["motor"]
    corto = int(0.03 * FS)
    nada = cambio(total, hasta, False), voz_en_huecos(a, b, voz_a, voz_b, desde, hasta, beat, cfg), 0.0
    if hasta - desde < 4 * beat or b.huella["voz_umbral"] >= 0:
        return nada

    def frases(voz, umbral):
        if umbral >= 0:
            return np.zeros((0, 2))
        return v.frases(v.limpiar(v.nivel_db(voz, FS) > umbral, h), h) * FS

    fa = frases(voz_a, a.huella["voz_umbral"])
    fb = frases(voz_b, b.huella["voz_umbral"] + 20 * np.log10(igualar(a, b)))
    fb = fb[(fb[:, 0] >= desde - corto) & (fb[:, 0] < hasta)]
    lugares = [float(q) for _, q in fa if desde <= q < hasta]
    if not any(p < desde < q for p, q in fa):
        lugares.append(float(desde))
    mejor = (0.0, 0.0, 0.0)
    for t in lugares:
        siguen = fb[fb[:, 0] >= t - mc["relevo_solape_beats"] * beat]
        if len(siguen):
            canta = float((np.minimum(siguen[:, 1], hasta) - siguen[:, 0]).sum()) / beat
            mejor = max(mejor, (canta, t, float(siguen[0, 0])))
    canta, t, p = mejor
    if canta < mc["relevo_minimo_beats"]:
        return nada
    return (curva(total, [(t + corto, 1), (t + 3 * corto, 0)]), curva(total, [(p - 2 * corto, 0), (p - corto, 1)]), canta)


def anticipar(a, b, ya: np.ndarray, e: Entrada, hasta: int, armonia: float, beat: float, cfg: dict, voz: str = "relevo") -> np.ndarray:
    """B antes de entrar, sin batería ni bajo: su melodía crece y su voz toma el lugar de la de A.

    `voz`: "relevo" calla a A en `ya`, "huecos" respeta a A y "nada" deja muda a B hasta la entrada.
    """
    total, yb = e.cruda.shape[1], e.cruda.copy()
    entra = cambio(total, hasta, True)
    for capa in (BATERIA, BAJO):
        yb[capa] *= entra
    tope = cfg["motor"]["anticipo_melodia"] * float(np.clip((armonia - 0.3) / 0.4, 0, 1)) if e.beats else 0.0
    sube = curva(total, [(e.desde, 0.0), ((e.desde + hasta) / 2, tope), (hasta, tope)]) if e.beats else np.zeros((total, 1), np.float32)
    yb[MELODIA] = sin_graves(yb[MELODIA], 200) * sube * (1 - entra) + yb[MELODIA] * entra
    if voz == "relevo":
        va, vb, e.canta = relevo(a, b, ya[VOZ], e.cruda[VOZ], e.desde, hasta, beat, cfg)
        ya[VOZ] *= va
        yb[VOZ] *= vb
    else:
        yb[VOZ] *= voz_en_huecos(a, b, ya[VOZ], e.cruda[VOZ], e.desde if voz == "huecos" else hasta, hasta, beat, cfg)
    return yb


def soltar(ya: np.ndarray, cruda: np.ndarray, en: int, beat: float, armonia: float, cfg: dict) -> int:
    """A no se corta en seco: su percusión sin graves y su melodía se apagan bajo B. Devuelve dónde termina."""
    total, fin = ya.shape[1], int(en + cfg["motor"]["soltar_beats"] * beat)
    entra = cambio(total, en, True)
    ya[BATERIA] += sin_graves(cruda[BATERIA], 300) * entra * curva(total, [(en, 0.6), (fin, 0.0)])
    # Si las notas chocan con las de B, la melodía se va antes y más baja
    tope = 0.6 * float(np.clip((armonia - 0.3) / 0.4, 0.15, 1))
    ya[MELODIA] += sin_graves(cruda[MELODIA], 200) * entra * curva(total, [(en, tope), ((en + fin) / 2, 0.35 * tope), (fin, 0.0)])
    return fin


def dar_cuerpo(yb: np.ndarray, cruda: np.ndarray, en: int, beat: float, cfg: dict) -> float:
    """Si B entra con menos graves que los que tenía A, los sube un rato. Devuelve los dB añadidos."""
    total, n = yb.shape[1], int(16 * beat)
    nivel = lambda x: 10 * np.log10(1e-9 + float((x[:2] ** 2).sum(0).mean()))
    falta = nivel(cruda[:, max(0, en - n): en]) - nivel(yb[:, en: en + n])
    db = float(np.clip(falta, 0, cfg["motor"]["cuerpo_max_db"]))
    if db < 0.5 or nivel(yb[:, en: en + n]) < -45:  # B sin base ahí: no hay nada que subir
        return 0.0
    g = curva(total, [(en - 1, 0), (en, db), (en + n, db), (en + 2.5 * n, 0)])
    yb[:2] *= 10 ** (g / 20)
    return db


def nivelar(ya: np.ndarray, yb: np.ndarray, marcas: np.ndarray, puente: int, salto: float) -> np.ndarray:
    """Mueve el volumen del puente como lo haría un DJ con el fader: ni se hunde ni explota. Fuera del puente no toca nada."""
    from dj_auto.analisis.volumen import nivel, ponderar

    y = ponderar(ya.sum(0) + yb.sum(0), FS) ** 2
    compas = int(np.median(np.diff(marcas)))
    mide = lambda p: nivel(y[max(0, p): p + compas])
    antes, despues = mide(int(marcas[0]) - compas), mide(int(marcas[puente]))
    ideal = np.linspace(antes, despues, puente + 2)[1:-1]
    ahora = np.array([mide(int(p)) for p in marcas[:puente]])
    falta = np.clip(ideal - ahora, -6, 6)
    db = np.sign(falta) * np.maximum(0, np.abs(falta) - 0.4 * salto)  # deja pasar los cambios que no molestan
    centros = [(int(p) + compas // 8, g) for p, g in zip(marcas[:puente], db)]
    puntos = [(int(marcas[0]), 0.0), *centros, (int(marcas[puente]) - compas // 16, db[-1]), (int(marcas[puente]), 0.0)]
    return 10 ** (curva(ya.shape[1], puntos) / 20)


def aclarar_voz(r: Mezcla, cfg: dict) -> float:
    """Mientras B canta antes del cambio, las melodías le dejan lugar para que se le entienda. Devuelve cuántos dB bajan como mucho.

    El ritmo no se toca. Cada frase tiene un solo volumen: así no se oye subir y bajar.
    """
    from scipy.signal import butter, sosfilt

    mc, cuadro = cfg["motor"], 0.1       # segundos: lo que dura una sílaba corta
    paso = int(cuadro * FS)
    tramo = np.s_[r.inicio: r.inicio + (r.entrada - r.inicio) // paso * paso]
    if r.entrada - r.inicio < 8 * paso:
        return 0.0
    voz = np.abs(r.b[VOZ][tramo]).max(1).reshape(-1, paso).max(1)
    canta = voz > 10 ** (cfg["huella"]["voz_minimo_db"] / 20)
    canta &= voz > voz.max() * 10 ** (-cfg["huella"]["voz_bajo_pico_db"] / 20)
    if not canta.any():
        return 0.0
    filtro = butter(4, [300, 4000], "band", fs=FS, output="sos")      # donde se entienden las palabras
    fuerza = lambda x: (sosfilt(filtro, x[tramo].mean(1)) ** 2).reshape(-1, paso).mean(1)
    voces, fijo, melodias = fuerza(r.b[VOZ]), fuerza(r.a[[BATERIA, BAJO, VOZ]].sum(0) + r.b[[BATERIA, BAJO]].sum(0)), fuerza(r.a[MELODIA] + r.b[MELODIA])
    de_a = fuerza(r.a.sum(0))
    g, minimo = np.ones(len(canta) + 1), 10 ** (-mc["voz_cede_db"] / 20)
    junta = round(1.0 / cuadro)
    donde = np.flatnonzero(canta)
    for f in np.split(donde, np.flatnonzero(np.diff(donde) > junta) + 1):
        q = np.s_[f[0]: f[-1] + 1]
        si = canta[q]
        suya, ritmo, notas = (float(np.median(x[q][si])) for x in (voces, fijo, melodias))      # la mediana: un golpe suelto no tapa una frase
        if np.median(de_a[q][si]) < 0.05 * (ritmo + notas):       # B ya está sola: así es su canción
            continue
        g[q] = np.clip(np.sqrt(max(0.0, suya / 10 ** (mc["voz_clara_db"] / 10) - ritmo) / (notas + 1e-12)), minimo, 1)
    g[-1] = g[-2]
    if g.min() > 0.9:
        return 0.0
    antes, despues = 2, 4
    ancho = np.array([g[max(0, i - despues): i + antes + 1].min() for i in range(len(g))])       # baja un poco antes de la frase y vuelve sin prisa
    ancho = np.convolve(np.pad(ancho, antes, mode="edge"), np.ones(2 * antes + 1) / (2 * antes + 1), "valid")
    total = r.a.shape[1]
    y = np.interp(np.arange(total), np.r_[r.inicio - 3 * antes * paso, r.inicio + np.arange(len(ancho)) * paso, r.entrada + 2 * despues * paso], np.r_[1.0, ancho, 1.0])
    y[: r.inicio] = 1.0
    if y[r.inicio] < 1:      # nunca de golpe: antes del puente todo queda como estaba
        n = min(3 * antes * paso, total - r.inicio)
        y[r.inicio: r.inicio + n] = np.maximum(y[r.inicio: r.inicio + n], np.linspace(1, 0, n))
    for x in (r.a, r.b):
        x[MELODIA] *= y[:, None].astype(np.float32)
    return round(-20 * float(np.log10(g.min())), 1)


def nota_cuerpo(db: float) -> list[str]:
    return [f"Graves de B reforzados {db:.1f} dB al entrar"] if db else []


def nota_anticipo(e: Entrada) -> list[str]:
    if e.canta:
        return [f"La voz de B canta {e.canta:.0f} beats sobre A antes del cambio"]
    if e.beats:
        return [f"La melodía de B se asoma {e.beats} beats antes; su voz espera porque A no deja un buen lugar"]
    return ["Sin anticipo de B: no había espacio o el tempo es muy distinto"]
