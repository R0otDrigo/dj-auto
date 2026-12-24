"""Recetas inventadas, coros del modelo y estirado en varios procesos."""

import copy

import numpy as np
import pytest
from test_motor import CFG, FS, detector, falsa, pareja  # noqa: F401

from dj_auto.huella import ganchos
from dj_auto.motor import estirar, medir, mezclar
from dj_auto.tecnicas.inventada import COLA, Buscador, falta_frase


def buscador(semilla, **k):
    pa, pb = np.tile([1.0, 0.5, 0.8, 0.0], (8 + COLA, 1)), np.tile([0.9, 0.5, 0.9, 0.6], (8 + COLA, 1))
    return Buscador(pa, pb, 2.5, 2.8, 0.7, k.get("armonia", 0.7), np.random.default_rng(semilla))


def test_la_busqueda_mejora_al_azar_y_respeta_lo_fijo():
    b = buscador(1)
    v, bajo, nota = b.buscar()
    z = np.random.default_rng(9)
    azar, ba = z.integers(0, 4, (500, 4, 8 + COLA)), z.integers(0, 9, 500)
    b.fijar(azar, ba)
    assert nota > np.percentile(b.nota(azar, ba), 99)
    assert (v[2:, 8:] == 3).all() and (v[:2, -1] == 0).all() and 0 <= bajo <= 8


def test_semillas_distintas_dan_recetas_distintas():
    recetas = {(tuple(v.ravel()), bajo) for v, bajo, _ in (buscador(s).buscar() for s in range(6))}
    assert len(recetas) >= 4
    a, b = buscador(3).buscar(), buscador(3).buscar()
    assert (a[0] == b[0]).all() and a[1] == b[1]


def test_inventada_cumple_las_reglas(pareja, detector):  # noqa: F811
    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    propias = [c for c in candidatas if c.tecnica.nombre == "inventada"][:4]
    assert propias
    buenas = 0
    for c in propias:
        r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
        med = medir.medir(r, a, b, detector, CFG)
        assert med["voces_juntas_beats"] <= CFG["reglas"]["voces_juntas_beats"]
        assert med["bajos_juntos_beats"] <= CFG["reglas"]["bajos_juntos_beats"]
        assert not med["clics_en"] and r.receta["capas"]
        assert np.abs(r.a[:, r.fin + FS // 10:]).max() < 1e-4   # A se fue del todo
        # La voz sintética entra y sale de golpe: su salto es de la canción, como en test_motor
        buenas += not [x for x in medir.reglas_rotas(med, r, CFG["reglas"]) if "salto" not in x]
    assert buenas == len(propias)


def test_a_termina_su_frase_sobre_el_puente(pareja):  # noqa: F811
    a, b = pareja
    h = a.huella
    beats = falta_frase(h)
    k = int(h["frag"][int(np.flatnonzero(beats > 0)[0])]) if (beats > 0).any() else None
    # Las frases sintéticas caben en 8 beats: ninguna empieza antes de un compás de 8, así que se corre una a mano
    x = h["tiempos"][h["frag"]]
    i = len(x) // 2
    otra = h | {"frases": np.array([[x[i] - 2.0, x[i] + 1.5]])}
    assert falta_frase(otra)[i] == pytest.approx(1.5 * h["bpm"] / 60, abs=0.05)
    assert falta_frase(otra)[i + 6] == 0 and (k is None or beats.max() < 8)


def test_los_coros_del_modelo_mandan():
    h = copy.copy(falsa("a", 96, (3,), 1).huella)
    x = h["tiempos"][h["compases"]]
    corte = [0, 8, 16, 24, 32, 48, len(x) - 1]
    nombres = ["intro", "verse", "chorus", "inst", "chorus", "outro"]
    partes = [{"label": n, "start": float(x[p]) + 0.1, "end": float(x[q]) + 0.1} for n, p, q in zip(nombres, corte, corte[1:])]
    h |= ganchos.con_estructura(h, partes)
    assert [16, 24] in h["hits"][:, :2].tolist() and [32, 48] in h["hits"][:, :2].tolist()
    k = h["frag_compas"].tolist()
    corta, sale = ganchos.corta_coro(h, 0), ganchos.al_salir(h, 0)
    assert corta[k.index(20)] and corta[k.index(40)] and not corta[k.index(48)] and not corta[k.index(16)]
    assert sale[k.index(48)] > 0.7 > sale[k.index(40)]
    assert ganchos.al_entrar(h, 0)[k.index(32)] > 0.7
    assert (h["en_seccion"][[8, 16, 32]] == 0).all()


def test_estirar_en_varios_procesos_da_lo_mismo(monkeypatch):
    z = np.random.default_rng(0)
    x = np.sin(2 * np.pi * 220 * np.arange(20 * FS) / FS)[None].repeat(8, 0).astype(np.float32) * 0.3
    origen = np.arange(1, 30) * FS / 2 + z.normal(0, 400, 29)
    destino = np.arange(29) * FS * 0.52
    y = estirar.deformar(x, origen, destino, 5)
    monkeypatch.setattr(estirar, "_ayudantes", lambda: None)
    assert np.abs(y - estirar.deformar(x, origen, destino, 5)).max() < 1e-5
    assert y.shape[1] == int(round(destino[-1]))


def test_vigilante_detiene_y_deja_pasar(monkeypatch):
    import sys

    sys.path.insert(0, "herramientas")
    import vigilar

    monkeypatch.setattr(sys, "argv", ["v", sys.executable, "-c", "print(1)"])
    monkeypatch.setattr(vigilar, "RAM_LIBRE_GB", 0.0)
    monkeypatch.setattr(vigilar, "tarjeta", lambda: (10**6, 0, 0))
    assert vigilar.main() == 0
    monkeypatch.setattr(sys, "argv", ["v", sys.executable, "-c", "import time; time.sleep(20)"])
    monkeypatch.setattr(vigilar, "RAM_LIBRE_GB", 10.0**6)
    assert vigilar.main() == 3
