"""Mide el audio ya renderizado y aplica las reglas duras."""

from __future__ import annotations

import numpy as np

from dj_auto.analisis.volumen import nivel, ponderar
from dj_auto.huella import voz as v
from dj_auto.huella.calcular import ataques
from dj_auto.tecnicas.base import BAJO, FS, VOZ, Mezcla


def _db(x: np.ndarray) -> np.ndarray:
    return v.nivel_db(x, FS)


CALLADA_DB = 12    # una voz bajada más que esto ya no se oye detrás de la otra canción


def frases_oidas(canta: np.ndarray, beat_s: float) -> np.ndarray:
    """Frases como las oye una persona, en cuadros de 10 ms (ver `voz.como_se_oyen`)."""
    return v.como_se_oyen(v.tramos(canta), beat_s / v.CUADRO_S).astype(int)


def frase_cortada(cruda: np.ndarray | None, suena: np.ndarray, umbral_db: float, h: dict, beat_s: float, entra: bool = False) -> float:
    """Segundos de una frase cantada que se pierden en el corte. Compara la voz sin apagar con la que de verdad suena.

    A (`entra` falso): la frase se oía y se apagó a medias; cuenta lo que le faltaba.
    B (`entra` verdadero): la frase empezó a oírse cuando ya iba; cuenta lo que ya había cantado.
    Una frase que no se oye nunca no cuenta: se calló entera, que es lo que se busca.
    """
    if cruda is None or umbral_db >= 0:
        return 0.0
    dc, ds = _db(cruda), _db(suena)
    n = min(len(dc), len(ds))
    dc, ds = dc[:n], ds[:n]
    canta = v.limpiar(dc > umbral_db, h)
    # Un roce de menos de `voz_minima_s` no es oír la frase: pasa cuando un eco de la palabra anterior cae en su arranque
    oye = v.limpiar(canta & (ds > dc - CALLADA_DB), h) & canta
    hay = np.flatnonzero(dc > -90)
    if not len(hay):
        return 0.0
    peor = 0.0
    for p, q in frases_oidas(canta, beat_s):
        o = np.flatnonzero(oye[p:q])
        if not len(o):
            continue
        if entra and p > hay[0] + 1:       # si la voz cruda empieza ahí mismo, no se sabe si la frase venía de antes
            peor = max(peor, o[0] * v.CUADRO_S)
        elif not entra and q < hay[-1] - 1:
            peor = max(peor, (q - p - 1 - o[-1]) * v.CUADRO_S)
    return float(round(peor, 2))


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


def _golpe(bateria: np.ndarray, t: np.ndarray) -> float:
    """Segundos entre los beats y la subida más fuerte de la batería, con la forma media de todos los beats.

    Un adorno suave antes del bombo no la engaña: se mide cuánto sube el volumen, no en qué proporción.
    """
    n = FS // 1000
    x = bateria.mean(1)
    e = np.convolve((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1), np.ones(4) / 4, "same")
    fuerza, sube = np.sqrt(e), np.zeros_like(e)
    sube[6:-6] = np.maximum(fuerza[12:] - fuerza[:-12], 0)
    c = np.round(t * FS / n).astype(int)
    c = c[(c > 60) & (c < len(sube) - 60)]
    if len(c) < 8:
        return float("nan")
    forma = sube[c[:, None] + np.arange(-60, 61)]
    return float(np.median(forma / (forma.max(1, keepdims=True) + 1e-9), 0).argmax() - 60) * n / FS


def confirmar(ga: np.ndarray, gb: np.ndarray, ta: np.ndarray, tb: np.ndarray) -> float:
    """Segundos que el golpe de B va después del de A, respecto a sus beats, con otra cuenta que la usada al colocar."""
    return _golpe(gb, tb) - _golpe(ga, ta)


def separacion(m: Mezcla, detector, detalle: dict | None = None, duda_ms: float = 8) -> float:
    """Distancia en ms entre los beats de A y los de B, detectados por separado en el audio.

    El detector marca algunas canciones corridas siempre igual (One More Time, unos 22 ms). Por eso cada beat se
    lleva al golpe real de la batería de su canción. Si una de las dos no tiene golpes claros, no se corrige ninguna.
    Una corrección grande solo vale si otra cuenta la confirma: si no, la medida aprobaría sus propios errores.
    """
    margen = int(8 * m.beat)
    a0, b1 = max(0, m.inicio - margen), min(len(m.a_cruda), m.fin + margen)
    ta, tb = (detector.analizar(x[a0:b1], FS).tiempos for x in (m.a_cruda, m.b_cruda))
    if m.a_golpes is not None and m.b_golpes is not None:
        ga, gb = ataques(m.a_golpes[a0:b1], ta, 8), ataques(m.b_golpes[a0:b1], tb, 8)
        if ga and gb and min(ga[1], gb[1]) >= 0.5:
            cambio, otra = gb[0] - ga[0], confirmar(m.a_golpes[a0:b1], m.b_golpes[a0:b1], ta, tb)
            vale = abs(cambio) * 1000 <= duda_ms or abs(otra - cambio) <= 0.012
            if detalle is not None:
                detalle["ritmo"] = {"cruda_ms": round(_distancia(m, ta * FS + a0, tb * FS + a0), 1), "correccion_ms": round(cambio * 1000, 1),
                                    "confirmada_ms": round(otra * 1000, 1), "corregida": bool(vale)}
            if vale:
                ta, tb = ta + ga[0], tb + gb[0]
    if detalle is not None and m.juntas:
        detalle["desfase"] = desfase(m, ta * FS + a0, tb * FS + a0)
    return _distancia(m, ta * FS + a0, tb * FS + a0)


def _distancia(m: Mezcla, ta: np.ndarray, tb: np.ndarray) -> float:
    if m.juntas:
        ini, fin = m.juntas
        ta, tb = (t[(t >= ini - 0.1 * m.beat) & (t <= fin + 0.1 * m.beat)] for t in (ta, tb))
        if len(ta) < 4 or len(tb) < 4:
            return float("nan")
        d = np.abs(ta[:, None] - tb[None]).min(1) / FS * 1000
        return float(np.percentile(d, 90))
    # Sin ritmos juntos: el primer beat de B contra donde caería el siguiente de A
    en = m.entrada if m.ritmo_en is None else m.ritmo_en
    ta, tb = ta[ta <= en + 4.2 * m.beat][-12:], tb[tb >= en - 0.1 * m.beat][:9]
    if len(ta) < 5 or len(tb) < 5:
        return float("nan")
    recta = lambda t: _ajustar(t, en)
    return abs(recta(ta) - recta(tb)) / FS * 1000


def desfase(m: Mezcla, ta: np.ndarray, tb: np.ndarray) -> dict:
    """Hacia qué lado y cuánto se corre B, qué tan parejo es, y cuánto diría una cuenta que no usa el detector.

    La segunda cuenta desliza la batería de B sobre la de A y busca dónde calzan mejor los golpes.
    """
    nada = {"ms": None, "dispersion_ms": None, "golpes_ms": None}
    ini, fin = m.juntas
    ta, tb = (t[(t >= ini - 0.1 * m.beat) & (t <= fin + 0.1 * m.beat)] for t in (ta, tb))
    if len(ta) < 8 or len(tb) < 8 or m.a_golpes is None or m.b_golpes is None:
        return nada
    d = tb - ta[np.abs(tb[:, None] - ta[None]).argmin(1)]
    # Cerca de medio beat el vecino salta de un lado al otro: se mide sobre el círculo del beat
    angulo = np.angle(np.exp(2j * np.pi * d / m.beat).mean())
    medio = angulo / (2 * np.pi) * m.beat
    resto = (d - medio + m.beat / 2) % m.beat - m.beat / 2
    n = FS // 500   # cuadros de 2 ms
    def sube(x):
        y = x[int(ini): int(fin)].mean(1)
        e = np.sqrt((y[: len(y) // n * n].reshape(-1, n) ** 2).mean(1))
        s = np.maximum(0, np.diff(np.convolve(e, np.ones(3) / 3, "same")))
        return s / (s.std() + 1e-9)
    ga, gb = sube(m.a_golpes), sube(m.b_golpes)
    tope = int((0.06 * FS if abs(medio) < 0.045 * FS else 0.55 * m.beat) / n)
    lados = np.arange(-tope, tope + 1)
    calza = [float((ga[max(0, -k): len(ga) - max(0, k)] * gb[max(0, k): len(gb) - max(0, -k)]).mean()) for k in lados]
    ms = 1000 / FS
    return {"ms": round(float(medio * ms), 1), "dispersion_ms": round(float(np.percentile(np.abs(resto), 90) * ms), 1),
            "golpes_ms": round(float(lados[int(np.argmax(calza))] * n * ms), 1)}


def correccion(med: dict, rotas: list[str], reglas: dict, ya: dict) -> dict:
    """Qué cambiar para que los golpes calcen, o vacío si no se puede arreglar. `ya`: lo que se cambió antes.

    Solo si lo único malo es el ritmo. Si B va corrida de forma pareja y las dos cuentas dicen lo mismo, se mueve. Si el pulso
    de alguna baila, cada beat se pega a su golpe real. Después se vuelve a medir con el mismo límite.
    """
    d = med.get("desfase") or {}
    if not rotas or not all("beats separados" in x for x in rotas) or d.get("ms") is None:
        return {}
    parejo = d["dispersion_ms"] <= reglas["separacion_ms"]
    if parejo and "correr" not in ya and abs(d["ms"]) >= 3 and abs(d["ms"] - d["golpes_ms"]) <= 12:
        return {"correr": -d["ms"] * FS / 1000}
    if "pegado" not in ya and med["separacion_ms"] <= 3 * reglas["separacion_ms"]:
        return {"pegado": True}
    return {}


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


def cuerpo(m: Mezcla, ponderada: np.ndarray | None = None) -> dict:
    """Lo que se siente al oír el puente: si suena opaco (sin agudos), vacío (sin fuerza), cuánto dura y cuánto cambia la batería."""
    from scipy.signal import butter, sosfilt

    x, n = m.a.sum(0) + m.b.sum(0), FS // 10
    e = lambda y: (y[: len(y) // n * n].reshape(-1, n, y.shape[1]) ** 2).mean((1, 2))
    # Ventana de un compás: así un platillo que suena una vez por compás no parece ir y venir
    w = max(5, int(round(4 * m.beat / n)))
    suave = lambda y: 10 * np.log10(np.convolve(np.pad(y, (w // 2, w - 1 - w // 2), "edge"), np.ones(w) / w, "valid") + 1e-9)
    todo, agudos = suave(e(ponderar(x, FS) if ponderada is None else ponderada)), suave(e(sosfilt(butter(4, 4000, "highpass", fs=FS, output="sos"), x, axis=0)))
    i, f, fin = m.inicio // n, m.fin // n, len(todo)
    antes, despues = slice(max(0, i - 100), max(5, i)), slice(min(f + 10, fin - 20), min(fin, f + 110))
    puente = slice(max(0, i - 5), min(fin, f + 20))
    menor = lambda y: min(np.median(y[antes]), np.median(y[despues]))   # contra la más suave de las dos
    # Una canción casi sin agudos no se puede opacar: ahí la medida no dice nada
    tiene = menor(agudos) > menor(todo) - 30
    golpe = lambda y, z: float(10 * np.log10(np.median(e(y[0])[z]) + 1e-9))
    return {"opaco_s": round(_racha(agudos[puente] < menor(agudos) - 6) * 0.1 / v.CUADRO_S, 1) if tiene else 0.0,
            "vacio_s": round(_racha(todo[puente] < menor(todo) - 6) * 0.1 / v.CUADRO_S, 1),
            "dura_s": round((m.fin - m.inicio) / FS, 1),
            "bateria_db": round(float(np.clip(golpe(m.b, despues) - golpe(m.a, antes), -20, 20)), 1)}


def terminar(m: Mezcla, cfg: dict) -> tuple[np.ndarray, float, np.ndarray]:
    """Suma y ajusta el volumen general sin limitador: nunca satura. Devuelve también la mezcla filtrada como la oye el oído."""
    x = m.a.sum(0) + m.b.sum(0)
    pico = float(np.abs(x).max())
    from dj_auto.analisis.volumen import lufs

    oida = ponderar(x, FS)
    g = min(10 ** ((cfg["motor"]["volumen_lufs"] - lufs(x, FS, oida)) / 20), cfg["motor"]["pico_maximo"] / max(pico, 1e-6))
    return (x * g).astype(np.float32), g, oida


def medir(m: Mezcla, a, b, detector, cfg: dict) -> dict:
    x, g, oida = terminar(m, cfg)
    beat_s = m.beat / FS
    h = cfg["huella"]
    igual = 20 * np.log10(max(1e-6, 10 ** (np.clip(a.huella["lufs"] - b.huella["lufs"], -9, 9) / 20)))
    va = v.limpiar(_db(m.a[VOZ]) > a.huella["voz_umbral"], h) if a.huella["voz_umbral"] < 0 else np.zeros(1, bool)
    vb = v.limpiar(_db(m.b[VOZ]) > b.huella["voz_umbral"] + igual, h) if b.huella["voz_umbral"] < 0 else np.zeros(1, bool)
    n = min(len(va), len(vb))
    # Los bajos se comparan con el nivel propio de cada canción
    ref = lambda c: float(np.percentile(c.huella["db"][:, BAJO], 75))
    ba, bb = _db(m.a[BAJO]) > ref(a) - 12, _db(m.b[BAJO]) > ref(b) + igual - 12

    y = (oida * g) ** 2
    cuatro, detalle = int(4 * m.beat), {}
    saltos = [nivel(y[u: u + cuatro]) - nivel(y[max(0, u - cuatro): u])
              for u in sorted({m.inicio, m.entrada, m.fin}) if u + cuatro <= len(y)]
    return {
        "voces_juntas_beats": round(_racha(va[:n] & vb[:n]) / beat_s, 2),
        "frase_cortada_a_s": frase_cortada(m.a_voz, m.a[VOZ], a.huella["voz_umbral"], h, beat_s),
        "frase_cortada_b_s": frase_cortada(m.b_voz, m.b[VOZ], b.huella["voz_umbral"] + igual, h, beat_s, entra=True),
        "bajos_juntos_beats": round(_racha(ba & bb) / beat_s, 2),
        "separacion_ms": round(separacion(m, detector, detalle, cfg["reglas"]["confirmar_ms"]), 1),
        **detalle,
        "estirado": round(m.estirado, 3),
        **cuerpo(m, oida),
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
    if med.get("estirado", 0) > reglas["tempo_max"]:
        r.append(f"una canción se estira {med['estirado'] * 100:.1f} %")
    # Queja repetida al escuchar: la frase se corta antes de terminar. Así el texto se cuenta igual en `motivos` de la sesión
    if med.get("frase_cortada_a_s", 0) > reglas.get("frase_cortada_s", np.inf):
        r.append(f"la voz de A pierde {med['frase_cortada_a_s']} s de su frase")
    if med.get("frase_cortada_b_s", 0) > reglas.get("frase_cortada_s", np.inf):
        r.append(f"la voz de B entra con {med['frase_cortada_b_s']} s de su frase ya cantados")
    if med.get("hueco_s", 0) > reglas["hueco_s"]:
        r.append(f"hueco casi en silencio de {med['hueco_s']} s")
    if med.get("dura_s", 99) < reglas.get("mezcla_min_s", 0):
        r.append(f"cambio brusco: dura {med['dura_s']} s")
    if med.get("opaco_s", 0) > reglas.get("opaco_s", 99):
        r.append(f"suena opaco {med['opaco_s']} s")
    if med.get("vacio_s", 0) > reglas.get("vacio_s", 99):
        r.append(f"se siente vacío {med['vacio_s']} s")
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
