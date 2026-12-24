"""Mide el audio ya renderizado y aplica las reglas duras."""

from __future__ import annotations

import numpy as np

from dj_auto.analisis.volumen import nivel, ponderar
from dj_auto.huella import voz as v
from dj_auto.tecnicas.base import BAJO, FS, VOZ, Mezcla


def _db(x: np.ndarray) -> np.ndarray:
    return v.nivel_db(x, FS)


def _racha(x: np.ndarray) -> float:
    """Duración en segundos del tramo más largo en True."""
    t = v.tramos(x)
    return float((t[:, 1] - t[:, 0]).max() * v.CUADRO_S) if len(t) else 0.0


def clics(x: np.ndarray, uniones: list[int]) -> list[float]:
    """Uniones con un salto de muestra impropio de la música cercana. Devuelve segundos."""
    malos, y = [], np.abs(np.diff(x.mean(1), n=2, prepend=[0, 0]))
    for u in uniones:
        a, b = max(0, u - int(0.003 * FS)), u + int(0.003 * FS)
        # Un golpe de batería natural también es brusco: se compara con los golpes vecinos
        lejos = np.r_[y[max(0, u - 2 * FS): a], y[b: u + 2 * FS]]
        if len(lejos) and b > a and y[a:b].max() > 1.5 * lejos.max() + 0.02:
            malos.append(round(u / FS, 2))
    return malos


def separacion(m: Mezcla, detector) -> float:
    """Distancia en ms entre los beats de A y los de B, detectados por separado en el audio."""
    margen = int(8 * m.beat)
    a0, b1 = max(0, m.inicio - margen), min(len(m.a_cruda), m.fin + margen)
    ta = detector.analizar(m.a_cruda[a0:b1], FS).tiempos * FS + a0
    tb = detector.analizar(m.b_cruda[a0:b1], FS).tiempos * FS + a0
    if m.juntas:
        ini, fin = m.juntas
        ta, tb = (t[(t >= ini - 0.1 * m.beat) & (t <= fin + 0.1 * m.beat)] for t in (ta, tb))
        if len(ta) < 4 or len(tb) < 4:
            return float("nan")
        d = np.abs(ta[:, None] - tb[None]).min(1) / FS * 1000
        return float(np.percentile(d, 90))
    # Sin ritmos juntos: el primer beat de B contra donde caería el siguiente de A
    ta, tb = ta[ta <= m.entrada + 4.2 * m.beat][-12:], tb[tb >= m.entrada - 0.1 * m.beat][:9]
    if len(ta) < 5 or len(tb) < 5:
        return float("nan")
    recta = lambda t: _ajustar(t, m.entrada)
    return abs(recta(ta) - recta(tb)) / FS * 1000


def _ajustar(t: np.ndarray, cerca: float) -> float:
    """Beat de una rejilla recta ajustada a `t` que cae más cerca de una muestra."""
    paso = np.median(np.diff(t))
    n = np.round((t - t[0]) / paso)
    paso, origen = np.polyfit(n, t, 1)
    return origen + paso * np.round((cerca - origen) / paso)


def hueco(y: np.ndarray, m: Mezcla, caida_db: float) -> float:
    """Segundos seguidos casi en silencio dentro de la transición. `y` es la energía ponderada."""
    a, b = max(0, int(m.inicio - 4 * m.beat)), min(len(y), int(m.fin + 4 * m.beat))
    n = FS // 20
    e = y[a: a + (b - a) // n * n].sum(-1).reshape(-1, n).mean(1)
    if len(e) < 10:
        return 0.0
    db = 10 * np.log10(e + 1e-12)
    return _racha(db < np.median(db) - caida_db) * 5.0


def terminar(m: Mezcla, cfg: dict) -> tuple[np.ndarray, float]:
    """Suma y ajusta el volumen general sin limitador: nunca satura."""
    x = m.a.sum(0) + m.b.sum(0)
    pico = float(np.abs(x).max())
    from dj_auto.analisis.volumen import lufs

    g = min(10 ** ((cfg["motor"]["volumen_lufs"] - lufs(x, FS)) / 20), cfg["motor"]["pico_maximo"] / max(pico, 1e-6))
    return (x * g).astype(np.float32), g


def medir(m: Mezcla, a, b, detector, cfg: dict) -> dict:
    x, g = terminar(m, cfg)
    beat_s = m.beat / FS
    h = cfg["huella"]
    igual = 20 * np.log10(max(1e-6, 10 ** (np.clip(a.huella["lufs"] - b.huella["lufs"], -9, 9) / 20)))
    va = v.limpiar(_db(m.a[VOZ]) > a.huella["voz_umbral"], h) if a.huella["voz_umbral"] < 0 else np.zeros(1, bool)
    vb = v.limpiar(_db(m.b[VOZ]) > b.huella["voz_umbral"] + igual, h) if b.huella["voz_umbral"] < 0 else np.zeros(1, bool)
    n = min(len(va), len(vb))
    # Los bajos se comparan con el nivel propio de cada canción
    ref = lambda c: float(np.percentile(c.huella["db"][:, BAJO], 75))
    ba, bb = _db(m.a[BAJO]) > ref(a) - 12, _db(m.b[BAJO]) > ref(b) + igual - 12

    y = ponderar(x, FS) ** 2
    cuatro = int(4 * m.beat)
    saltos = [nivel(y[u: u + cuatro]) - nivel(y[max(0, u - cuatro): u])
              for u in sorted({m.inicio, m.entrada, m.fin}) if u + cuatro <= len(y)]
    return {
        "voces_juntas_beats": round(_racha(va[:n] & vb[:n]) / beat_s, 2),
        "bajos_juntos_beats": round(_racha(ba & bb) / beat_s, 2),
        "separacion_ms": round(separacion(m, detector), 1),
        "hueco_s": round(hueco(y, m, cfg["reglas"]["hueco_db"]), 2),
        "salto_db": round(max(saltos, key=abs), 1) if saltos else 0.0,
        "pico": round(float(np.abs(x).max()), 3),
        "clics_en": clics(x, m.uniones),
        "ganancia": g,
        "audio": x,
    }


def reglas_rotas(med: dict, m: Mezcla, reglas: dict) -> list[str]:
    r = []
    if med["voces_juntas_beats"] > reglas["voces_juntas_beats"]:
        r.append(f"dos voces juntas {med['voces_juntas_beats']} beats")
    if med["bajos_juntos_beats"] > reglas["bajos_juntos_beats"]:
        r.append(f"dos bajos juntos {med['bajos_juntos_beats']} beats")
    if not med["separacion_ms"] <= reglas["separacion_ms"]:  # también rechaza lo que no se pudo medir
        r.append(f"beats separados {med['separacion_ms']} ms")
    if abs(med["salto_db"]) > reglas["salto_intencional_db" if m.salto_intencional else "salto_db"]:
        r.append(f"salto de volumen de {med['salto_db']} dB")
    if med.get("hueco_s", 0) > reglas["hueco_s"]:
        r.append(f"hueco casi en silencio de {med['hueco_s']} s")
    if med["pico"] >= 1:
        r.append("saturación")
    if med["clics_en"]:
        r.append(f"clic en {med['clics_en']} s")
    return r


def limpieza(med: dict, m: Mezcla, reglas: dict) -> float:
    """1 si todo queda lejos de los límites."""
    usos = [med["separacion_ms"] / reglas["separacion_ms"], med["voces_juntas_beats"] / reglas["voces_juntas_beats"],
            med["bajos_juntos_beats"] / reglas["bajos_juntos_beats"]]
    if not m.salto_intencional:
        usos.append(abs(med["salto_db"]) / reglas["salto_db"])
    return float(np.clip(1 - 0.6 * max(usos) - 0.4 * np.mean(usos), 0, 1))
