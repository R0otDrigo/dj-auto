"""Cambios nuevos: respiro sin bombo entre tempos lejanos, despedida de la voz de A con eco y caída en el uno."""

import numpy as np
import pytest
from conftest import FS
from test_fusion import candidata
from test_motor import CFG, cumple, detector, falsa, pareja  # noqa: F401

from dj_auto.motor import mezclar
from dj_auto.motor.aprender import TECNICAS
from dj_auto import tecnicas
from dj_auto.tecnicas import base, fusion
from dj_auto.tecnicas.base import sin_graves


def test_toda_tecnica_entra_en_lo_aprendido():
    """Si falta en la lista, sus votos no le enseñan nada al modelo del gusto."""
    assert {t.nombre for t in tecnicas.todas()} <= set(TECNICAS)


@pytest.fixture(scope="module")
def lejana():
    return falsa("a", 96, (3,), 1), falsa("c", 122, (0, 2, 4, 6), 2)


def crudo(ya):
    return ya.copy()


def compas(llena):
    return [1.0, 1.0, llena, 0.0]


def test_el_respiro_solo_se_usa_si_b_lo_llena():
    mc = CFG["motor"]
    llena, floja = np.array([compas(1.0)] * 8), np.array([compas(0.0)] * 8) * 0.01
    assert fusion.respiros(8, llena, 3.0, 3.0, mc)[0] == (6, 8)          # dos compases, y B cae al quedar al frente
    assert fusion.respiros(8, floja, 3.0, 3.0, mc) == []                  # sin melodía ni voz quedaría un vacío
    corta = floja.copy()
    corta[7] = compas(1.0)
    assert fusion.respiros(8, corta, 3.0, 3.0, mc) == [(7, 8)]            # alcanza para uno
    for base_a, cae in fusion.respiros(12, np.array([compas(1.0)] * 12), 3.0, 3.0, mc):
        assert (12 - cae) % 4 == 0 and cae > base_a                       # B siempre cae al empezar una frase


def test_en_el_respiro_no_hay_bombo_ni_bajo(lejana, monkeypatch):
    a, b = lejana
    monkeypatch.setattr(fusion, "respiros", lambda puente, *_: [(puente - 2, puente)])
    c, m = candidata(a, b, "relevo de bases", 32)
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    borde, plan = int(0.03 * FS), r.receta["plan"]
    assert plan["cae"] - plan["base"] == 2
    respiro = slice(r.ritmo_en + borde, r.entrada - borde)
    assert np.abs(r.a[:2, respiro]).max() == 0 and np.abs(r.b[base.BAJO, respiro]).max() == 0
    graves = lambda x: float(((x - sin_graves(x, 150)) ** 2).mean())
    # Del bombo de B casi nada en el respiro; completo después
    assert graves(r.b[base.BATERIA, respiro]) < 0.02 * graves(r.b[base.BATERIA, r.entrada: r.entrada + 4 * FS])
    assert np.abs(r.b[:2, : r.ritmo_en - borde]).max() == 0
    assert np.abs(r.b[base.BATERIA, respiro]).max() > 0                   # su percusión aguda ya marca el tempo nuevo


def test_el_relevo_de_bases_sigue_cumpliendo_las_reglas(lejana, detector):  # noqa: F811
    a, b = lejana
    c, m = candidata(a, b, "relevo de bases", 32)
    cumple(a, b, c, m, detector)


def test_la_caida_suelta_los_graves_y_no_corta_a_a(pareja, detector):  # noqa: F811
    a, b = pareja
    c, m = candidata(a, b, "caída en el uno")
    r = cumple(a, b, c, m, detector)
    n = int(r.receta["sin_base"] * r.beat)
    tension = slice(r.entrada - n + int(0.05 * FS), r.entrada - int(0.05 * FS))
    assert np.abs(r.a[base.BAJO, tension]).max() == 0 and np.abs(r.b[:2, tension]).max() == 0
    assert np.abs(r.a[base.BATERIA, tension]).max() > 0                   # queda su percusión aguda
    assert np.abs(r.b[base.BATERIA, r.entrada: r.entrada + int(0.1 * FS)]).max() > 0.05      # B cae en su uno
    assert np.abs(r.a[:3, r.entrada + int(r.beat): r.entrada + int(4 * r.beat)]).max() > 0   # y A se apaga debajo, no se corta


def test_la_despedida_respeta_a_b(pareja):  # noqa: F811
    """La última palabra de A se repite solo si B todavía no canta."""
    a, b = pareja
    beat, total = int(0.6 * FS), int(30 * FS)
    s = np.arange(total) / FS
    voz = np.stack([0.3 * np.sin(2 * np.pi * 220 * s)] * 2, 1).astype(np.float32)
    ini, ent = 8 * beat, 24 * beat
    def armar(b_desde):
        ya, yb = np.zeros((4, total, 2), np.float32), np.zeros((4, total, 2), np.float32)
        ya[base.VOZ, ini: ent - 4 * beat] = voz[ini: ent - 4 * beat]
        yb[base.VOZ, b_desde:] = voz[b_desde:]
        return ya, yb
    ya, yb = armar(ent)
    assert fusion.despedir(a, b, crudo(ya), ya, yb, ini, ent, beat, CFG) == "si"
    assert np.abs(ya[base.VOZ, ent - 3 * beat: ent - 2 * beat]).max() > 0.05
    assert np.abs(ya[base.VOZ, ent + beat // 2:]).max() == 0              # termina antes de que cante B
    ya, yb = armar(ent - 4 * beat)
    antes = ya.copy()
    assert fusion.despedir(a, b, crudo(ya), ya, yb, ini, ent, beat, CFG) == "no" and np.array_equal(ya, antes)


def test_las_nuevas_compiten_sin_ventaja(pareja):  # noqa: F811
    """Entran por puntaje, como todas: ni primera obligada ni única opción."""
    candidatas, _, _ = mezclar.generar(*pareja, CFG)
    nombres = {c.tecnica.nombre for c in candidatas}
    assert "caída en el uno" in nombres and nombres >= {"eco y salida", "fusión por pistas", "inventada"}
