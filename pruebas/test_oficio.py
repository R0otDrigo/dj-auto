"""El oficio de los DJs: una mezcla se compara con cómo suenan los cambios de verdad, y eso pesa al elegir."""

import copy

import numpy as np
import pytest
from test_maestros import FS, anotar, cfg, cuatro_capas, unir  # noqa: F401
from test_motor import falsa

from dj_auto.motor import aprender, mezclar, oficio


@pytest.fixture(scope="module")
def pareja():
    return cuatro_capas(1, 160, 0.5), cuatro_capas(2, 160, 0.5)


def cambio(pareja, bateria_b: float = 1.0, bajo_sale: int = 16):
    """Un cambio de 8 compases entre dos canciones: el bajo se releva en el compás 16. Devuelve sus capas, sus beats y cuándo pasa."""
    (xa, ta), (xb, tb) = pareja
    xb = xb * np.array([bateria_b, 1, 1, 1], np.float32)[:, None, None]
    y, tm = unir((xa, ta), (xb, tb), 32, {0: 16, 1: bajo_sale, 2: 20, 3: 14}, {0: 16, 1: 16, 2: 12, 3: 20}, 128)
    return y, tm, float(tm[48]), float(tm[80])


def suena(pareja, **k):
    y, tm, desde, hasta = cambio(pareja, **k)
    return oficio.medidas(oficio.escuchar(y, tm), desde, hasta)


@pytest.fixture(scope="module")
def normal(pareja):
    return suena(pareja)


def ensenar(cfg, normal, cuantos=60, varia=0.3):  # noqa: F811
    """Cambios de DJ inventados: todos se parecen a `normal`, cada uno con su variación."""
    azar = np.random.default_rng(0)
    anotar(cfg, [{"suena": {k: round(float(v + azar.normal() * (0.1 * abs(v) + varia)), 4) for k, v in normal.items()}} for _ in range(cuantos)])


def test_oye_si_la_bateria_salta_de_nivel_y_si_el_bajo_suelta(pareja, normal):
    fuerte, aire = suena(pareja, bateria_b=2.5), suena(pareja, bajo_sale=14)
    assert fuerte["cambia_bateria"] == pytest.approx(normal["cambia_bateria"] + 8, abs=2.5) and fuerte["energia_sube"] > normal["energia_sube"] + 1
    assert aire["baja_bajo"] < normal["baja_bajo"] - 10 and aire["sin_bajo"] >= normal["sin_bajo"] + 5
    assert normal["tempo"] < 0.005 and normal["pulso"] < 0.01


def test_lo_que_suena_como_un_dj_saca_mejor_nota(cfg, pareja, normal):  # noqa: F811
    ensenar(cfg, normal)
    ref = oficio.referencia(cfg)
    buena, _ = oficio.nota(normal, ref)
    mala, lejos = oficio.nota(suena(pareja, bateria_b=4.0), ref)
    assert buena > 0.9 and mala < buena - 0.3 and "cambia_bateria" in lejos


def test_con_pocos_cambios_de_dj_no_opina(cfg, normal):  # noqa: F811
    assert oficio.referencia(cfg) is None and oficio.calificar(None, None, cfg) is None
    ensenar(cfg, normal, cfg["maestros"]["oficio_minimo"] - 1)
    assert oficio.referencia(cfg) is None


def test_sin_musica_a_los_lados_no_inventa(pareja):
    y, tm, *_ = cambio(pareja)
    x = oficio.escuchar(y, tm)
    assert oficio.medidas(x, float(tm[4]), float(tm[20])) is None and oficio.medidas(x, float(tm[100]), float(tm[124])) is None


def test_elige_la_union_como_un_dj_antes_de_armarla(cfg, normal):  # noqa: F811
    """Dos canciones iguales salvo que una suena mucho más fuerte de batería: con el oficio de los DJs gana la pareja pareja."""
    a, b = falsa("a", 100, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2)
    salta = copy.copy(b)
    salta.huella = b.huella | {"db": b.huella["db"] + np.array([12.0, 0, 0, 0])}
    antes = mezclar.generar(a, b, cfg)[0]
    assert antes and not any("oficio" in c.factores for c in antes)       # sin mezclas de DJ todo sigue igual
    ensenar(cfg, normal | {k: 0.0 for k in oficio.PREVIAS}, varia=3)
    igual, otra = (mezclar.generar(a, x, cfg)[0] for x in (b, salta))
    media = lambda cs: float(np.mean([c.factores["oficio"] for c in cs]))
    assert all(0 <= c.factores["oficio"] <= 1 for c in igual) and media(igual) > media(otra) + 0.2
    assert max(c.previo for c in igual) > max(c.previo for c in otra)


def test_el_voto_recuerda_que_tan_de_dj_sonaba():
    m = {"tecnica": "inventada", "beats": 32, "factores": {"oficio": 0.8}, "medidas": {"separacion_ms": 5, "salto_db": 0, "voces_juntas_beats": 0, "salto_tempo": 0.04}}
    x = aprender.ejemplo(m)
    assert x["oficio"] == 0.8 and x["salto_tempo"] == 0.04
    viejo = aprender.ejemplo(m | {"factores": {}, "medidas": {"separacion_ms": 5, "salto_db": 0, "voces_juntas_beats": 0}})
    assert "oficio" not in viejo and aprender._rasgos([x, viejo]).shape[0] == 2      # los votos de antes siguen sirviendo


def test_el_modelo_tiene_que_ganarle_tambien_a_no_opinar():
    """Si el gusto por cada técnica cambió con el tiempo, su promedio engaña. Ganarle a eso no prueba nada: con votos al azar parecía que había aprendido."""
    confianzas = []
    for semilla in range(10):
        azar, datos = np.random.default_rng(semilla), []
        for i in range(150):
            t = i % 6
            datos.append({"tecnica": aprender.TECNICAS[t], "beats": 16, "factores": {k: float(azar.random()) for k in aprender.FACTORES}, "separacion_ms": 5.0,
                          "salto_db": 0.0, "voces": 0.0, "receta": {}, "sesion": f"s{i // 5}", "buena": bool(azar.random() < (0.9 if (t < 3) == (i < 60) else 0.1))})
        confianzas.append(aprender._examinar(datos, 400.0)["confianza"])
    assert np.median(confianzas) < 0.2, confianzas
