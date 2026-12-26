"""Puntos de anclaje: B entra donde varias señales de su canción coinciden en que algo empieza (idea de DJustify)."""

import copy

import numpy as np
import pytest
from test_maestros import cfg  # noqa: F401
from test_motor import falsa

from dj_auto.huella import anclas
from dj_auto.motor import aprender, mezclar

BPM, N = 120, 128      # medio segundo por beat


def huella(**cambios):
    """Una canción quieta: todo suena parejo, sin voz, un solo acorde y dos secciones (la segunda desde el compás 8)."""
    h = {"tiempos": np.arange(N) * 60 / BPM + 0.5, "bpm": BPM, "compases": np.arange(0, N, 4), "voz_pasos": np.zeros(N * 4),
         "frases": np.zeros((0, 2)), "secciones": [{"desde": 0, "hasta": 8, "nombre": "intro"}, {"desde": 8, "hasta": 32, "nombre": "verse"}],
         "db": np.full((N, 4), -20.0), "acorde": np.full(N, 9), "confianza_acorde": np.ones(N)}
    return h | cambios


def silabas(desde: int, hasta: int) -> np.ndarray:
    """Voz cantando de un beat a otro: sílabas de medio beat con medio beat de aire entre ellas."""
    v = np.zeros(N * 4)
    for b in range(desde, hasta):
        v[4 * b: 4 * b + 2] = 1
    return v


def test_el_fin_de_frase_va_al_beat_siguiente_y_no_corta_entre_silabas():
    h = huella(voz_pasos=silabas(0, 8) + silabas(12, 16))
    assert anclas.fin_de_frase(h) == [8.0, 15.5]     # la última sílaba acaba en 7,5: se lleva al 8. Lo de adentro no cuenta


def test_los_graves_cuentan_solo_si_vuelven_tras_un_silencio_largo():
    db = np.full((N, 4), -20.0)
    db[30:32, 1] = -90     # 1 s sin bajo: es un respiro, no una entrada
    db[60:64, 1] = -90     # 2 s sin bajo: entra en el 64
    assert anclas.entradas_graves(huella(db=db)) == [64.0]


def test_la_vuelta_de_acordes_marca_donde_vuelve_a_empezar():
    acorde = np.full(N, 9)
    acorde[32:] = np.repeat(np.tile([0, 5, 7, 3], 12), 2)      # medio compás por acorde desde el beat 32
    eventos = anclas.eventos_de_acordes(huella(acorde=acorde))
    assert set(range(32, N, 8)) <= set(eventos)                # 16 s quieto en un acorde y luego la vuelta, cada 2 compases
    assert not set(eventos) & set(range(0, 32))


def test_vale_mas_donde_coinciden_mas_senales():
    db = np.full((N, 4), -20.0)
    db[56:64, 1] = -90
    t = np.arange(N) * 60 / BPM + 0.5
    h = huella(voz_pasos=silabas(48, 64) + silabas(72, 76), frases=np.array([[t[48], t[63] + 0.25], [t[72], t[75] + 0.25]]), db=db,
               secciones=[{"desde": 0, "hasta": 16, "nombre": "intro"}, {"desde": 16, "hasta": 24, "nombre": "verse"}, {"desde": 24, "hasta": 32, "nombre": "chorus"}])
    juntas = dict(anclas.consenso(h))
    assert set(juntas[64.0]) == {"frase", "seccion", "graves", "voz"}     # termina la frase, empieza la sección y vuelve el bajo
    assert anclas.valor(h, [64, 65, 96, 110]).tolist() == pytest.approx([1.0, 0.5, 1 / 3, 0.0])


def test_b_entra_donde_coinciden_las_senales(cfg):  # noqa: F811
    """Si en B hay un solo punto fuerte, las uniones que entran ahí suben y la mejor pasa a entrar ahí."""
    a, b = falsa("a", 100, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2)
    antes = mezclar.generar(a, b, cfg)[0]
    assert antes and all(0 <= c.factores["ancla"] <= 1 for c in antes)
    entra = lambda c: int(b.huella["frag"][c.j]) + c.tecnica.cruce(c.largo)[1]
    otra = next(c for c in antes if entra(c) != entra(antes[0]) and c.previo > antes[0].previo - 0.04)
    marcada = copy.copy(b)
    fuerza = np.zeros(len(b.huella["tiempos"]), np.int8)
    fuerza[entra(otra)] = 3
    marcada.huella = b.huella | {"anclas": fuerza}
    despues = mezclar.generar(a, marcada, cfg)[0]
    assert entra(despues[0]) == entra(otra) and despues[0].factores["ancla"] == 1.0
    assert all(c.factores["ancla"] <= 0.5 for c in despues if abs(entra(c) - entra(otra)) > 1)


def test_el_voto_recuerda_el_ancla_y_los_viejos_quedan_neutros():
    m = {"tecnica": "inventada", "beats": 32, "factores": {"ancla": 1.0}, "medidas": {"separacion_ms": 5, "salto_db": 0, "voces_juntas_beats": 0}}
    con, viejo = aprender.ejemplo(m), aprender.ejemplo(m | {"factores": {}})
    assert con["ancla"] == 1.0 and "ancla" not in viejo
    x = aprender._rasgos([con, viejo])
    assert x[0, -1] == 1.0 and x[1, -1] == 0.0 and (x[0, :-1] == x[1, :-1]).all()     # un voto de antes no dice nada del ancla
