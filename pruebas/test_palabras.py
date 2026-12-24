"""Técnica "misma palabra": dónde se unen dos canciones que cantan lo mismo y cómo suena esa unión."""

import copy

import numpy as np
import pytest
from conftest import FS
from test_motor import CFG, cumple, detector, falsa  # noqa: F401

from dj_auto.analisis import palabras as analisis
from dj_auto.huella import palabras
from dj_auto.motor import mezclar
from dj_auto.tecnicas.misma_palabra import MismaPalabra


@pytest.mark.parametrize("dicha, raiz", [("¡Báilalo!", "bailalo"), ("bailaaaa", "baila"), ("noches,", "noche"), ("Corazón", "corazon"),
                                         ("que", ""), ("Sííí", ""), ("yo", ""), ("más", ""), ("...", ""), ("eh", "")])
def test_raiz(dicha, raiz):
    assert palabras.raiz(dicha) == raiz


def cantada(*palabras_, fragmentos=(0, 8, 16, 24)):
    """Un beat por segundo: las palabras van en (texto, beat, seguridad)."""
    h = {"tiempos": np.arange(64.0), "frag": np.array(fragmentos)}
    return h | palabras.colocar(h, [{"palabra": p, "inicio": b, "fin": b + 0.8, "prob": s} for p, b, s in palabras_], 0.5)


def test_solo_une_el_final_de_una_con_el_comienzo_de_la_otra():
    a = cantada(("fuego", 3, 0.9), ("noche", 14, 0.9), ("amor", 22, 0.9), ("quieres", 23, 0.9))
    b = cantada(("noche", 16, 0.9), ("de", 17, 0.9), ("amor", 18, 0.9), ("fuego", 29.5, 0.9))
    c = palabras.cruces(a, b)
    # fuego (3) queda antes del 8 y a 5,5 del 24; noche, justo antes y justo después del 16; amor, antes del 24 y tercera del 16
    assert set(c) == {(1, 3), (2, 2), (3, 2)}
    assert c[2, 2][0] > c[3, 2][0]                      # última con primera vale más que penúltima con tercera
    assert a["palabras"]["raiz"][c[2, 2][1]] == b["palabras"]["raiz"][c[2, 2][2]] == "noche"
    assert palabras.matriz(a, b).shape == (4, 4)


def test_b_puede_arrancar_antes_del_uno():
    """B canta "la | noche": su voz se abre en "la", y no puede pisar la última palabra de A."""
    b = cantada(("la", 15, 0.9), ("noche", 16, 0.9))
    f, _, ib, abre = palabras.cruces(cantada(("noche", 13, 0.9)), b)[2, 2]
    assert abre == -1 and b["palabras"]["raiz"][ib] == "noche"
    assert (2, 2) not in palabras.cruces(cantada(("noche", 15, 0.9)), b)
    # Una frase que viene de mucho antes no se abre por la mitad
    larga = cantada(*((p, 8 + n, 0.9) for n, p in enumerate(["uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho"])), ("noche", 16, 0.9))
    larga["palabras"]["beat"][:, 1] = larga["palabras"]["beat"][:, 0] + 1
    assert palabras.cruces(cantada(("noche", 13, 0.9)), larga)[2, 2][3] == 0


def test_una_palabra_dudosa_no_une():
    a, b = cantada(("noche", 14, 0.3)), cantada(("noche", 16, 0.9))
    assert not palabras.cruces(a, b)
    # Sigue ocupando su lugar: la anterior ya no es la última
    a = cantada(("fuego", 12, 0.9), ("noche", 14, 0.3))
    assert palabras.cruces(a, cantada(("fuego", 16, 0.9)))[2, 2][0] < palabras.cruces(cantada(("fuego", 12, 0.9)), cantada(("fuego", 16, 0.9)))[2, 2][0]


@pytest.fixture(scope="module")
def pareja():
    """Cantan 6 beats de cada 8 y cada frase empieza y termina con la misma palabra. Las de B abren junto con sus frases musicales."""
    par = (falsa("a", 96, (3,), 1), (3,)), (falsa("b", 100, (1, 3, 5, 7), 2), (1, 3, 5, 7))
    for c, silencios in par:
        t = c.huella["tiempos"]
        c.huella |= palabras.colocar(c.huella, [{"palabra": "Baila", "inicio": t[k + x], "fin": t[k + x + 1], "prob": 0.9}
                                                for k in range(0, 256, 8) if (k // 8) % 8 not in silencios for x in (1, 6)], 0.5)
    return tuple(c for c, _ in par)


def test_sin_letra_la_tecnica_no_aparece(pareja):
    a, b = (copy.copy(c) for c in pareja)
    con = {c.tecnica.nombre for c in mezclar.generar(a, b, CFG)[0]}
    a.huella = {k: v for k, v in a.huella.items() if k != "palabras"}
    sin = {c.tecnica.nombre for c in mezclar.generar(a, b, CFG)[0]}
    assert con - sin == {"misma palabra"}


def test_la_palabra_se_repite_a_tiempo_y_b_espera_callada(pareja, detector):  # noqa: F811
    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    c = next(c for c in candidatas if c.tecnica.nombre == "misma palabra")
    r = cumple(a, b, c, m, detector)   # las mismas reglas duras que las demás técnicas
    assert "«baila»" in r.notas[0]
    canta = lambda capa, desde, hasta: float(np.sqrt((capa[int(desde): int(hasta)] ** 2).mean()))
    k = r.entrada - 2 * r.beat                          # la última palabra de A va de 2 a 1 beats antes de la unión
    assert canta(r.a[3], k + 0.3 * r.beat, k + 0.7 * r.beat) > 0.05
    assert canta(r.b[3], r.inicio, r.entrada - 0.05 * FS) == 0
    assert canta(r.b[3], r.entrada + 1.3 * r.beat, r.entrada + 1.7 * r.beat) > 0.05
    assert np.abs(r.a[3, r.entrada:]).max() == 0


def test_el_eco_no_pasa_de_la_union():
    ya, beat = np.zeros((4, 10 * FS, 2), np.float32), FS // 2
    palabra = np.random.default_rng(1).normal(0, 0.1, (int(0.4 * FS), 2)).astype(np.float32)
    n = MismaPalabra._ecos(ya, palabra, 2 * FS, 4 * FS, beat, CFG)
    assert n == CFG["motor"]["palabra_ecos"] and np.abs(ya[3, 4 * FS:]).max() == 0 and np.abs(ya[:3]).max() == 0
    fuerza = [np.abs(ya[3, 2 * FS + i * beat: 2 * FS + i * beat + len(palabra)]).max() for i in range(1, n + 1)]
    assert fuerza == sorted(fuerza, reverse=True) and fuerza[-1] > 0
    assert MismaPalabra._ecos(ya, palabra, 2 * FS, 2 * FS + len(palabra), beat, CFG) == 0


def test_sin_whisper_no_hace_nada(cfg):
    assert analisis.completar(cfg, [{"id": "0" * 16}]) == 0
