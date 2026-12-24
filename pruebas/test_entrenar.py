"""Entrenar: qué parejas y qué técnicas se ponen a votar."""

import json
from collections import Counter

import numpy as np

from dj_auto import tecnicas
from dj_auto.motor import aprender, entrenar


def _ficha(n, bpm):
    return {"id": f"id{n}", "ruta": f"x/{n}.mp3", "bpm": bpm}


def test_las_parejas_reservadas_nunca_salen(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    (tmp_path / "ev").mkdir()
    (tmp_path / "ev" / "parejas_prueba.json").write_text(json.dumps({"parejas": [{"a": "id0", "b": "id1", "nombre_a": "0", "nombre_b": "1"}]}), "utf-8")
    fichas = [_ficha(n, 90 + n) for n in range(4)]
    hay = {frozenset((a["id"], b["id"])) for a, b in entrenar.parejas(cfg, fichas, np.random.default_rng(1), {})}
    assert frozenset(("id0", "id1")) not in hay and len(hay) == 5
    assert len(aprender.reservadas(cfg)) == 2


def test_primero_las_cercanas_y_las_que_menos_han_salido(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    fichas = [_ficha("a", 95), _ficha("b", 96), _ficha("c", 97), _ficha("lejos", 128)]
    primeras = Counter()
    for s in range(20):
        a, b = entrenar.parejas(cfg, fichas, np.random.default_rng(s), {"ida": 2})[0]
        primeras.update((a["id"], b["id"]))
    assert primeras["idlejos"] == 0 and primeras["ida"] == 0


def test_se_prueban_todas_las_tecnicas_que_existen(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    salen = set(entrenar.orden_tecnicas(cfg, np.random.default_rng(3), 300))
    assert salen == {t.nombre for t in tecnicas.todas()}
