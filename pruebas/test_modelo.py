"""Detector real sobre señales conocidas, con y sin GPU."""

import hashlib

import numpy as np
import pytest
import soundfile as sf
import torch
from conftest import FS, cancion_sintetica

from dj_auto.analisis.beats import DetectorBeats
from dj_auto.config import carpeta, elegir_perfil
from dj_auto.ficha import Biblioteca
from dj_auto.proceso import analizar, ruta_clics

LIMITE_S = 0.020  # regla dura del proyecto

CASOS = {
    "reggaeton_90": [60 / 90] * 100,
    "cumbia_101": [60 / 101] * 110,
    "tempo_variable": (60 / (96 + 5 * np.sin(np.arange(110) / 14))).tolist(),
}


@pytest.fixture(scope="module", params=["potente", "basico"])
def detector(request):
    from dj_auto import config

    c = config.cargar()
    perfil = elegir_perfil(c, request.param)
    if request.param == "potente" and not torch.cuda.is_available():
        pytest.skip("sin GPU")
    torch.set_num_threads(4)
    return DetectorBeats(perfil, carpeta(c, "modelos"), c["beats"])


@pytest.mark.parametrize("caso", CASOS)
def test_beats_y_unos(detector, caso):
    audio, reales = cancion_sintetica(CASOS[caso])
    b = detector.analizar(audio, FS)
    dentro = reales[4:-4]
    error = np.array([np.abs(b.tiempos - r).min() for r in dentro])
    unos_reales = reales[4:-4:4]
    error_uno = np.array([np.abs(b.tiempos[b.unos] - r).min() for r in unos_reales])
    print(f"\n{caso}: error medio {error.mean()*1000:.1f} ms, p95 {np.percentile(error, 95)*1000:.1f} ms, "
          f"máx {error.max()*1000:.1f} ms, unos {np.mean(error_uno < LIMITE_S):.2f}, "
          f"confianza {b.confianza_beat:.2f}/{b.confianza_uno:.2f}")
    assert np.mean(error < LIMITE_S) >= 0.95
    assert len(b.tiempos) == pytest.approx(len(reales), abs=4)
    assert np.mean(error_uno < LIMITE_S) >= 0.9
    assert b.unos.sum() == pytest.approx(len(reales) / 4, abs=2)  # tampoco deben sobrar


def test_proceso_completo_sin_tocar_musica(cfg, tmp_path):
    audio, _ = cancion_sintetica([0.6] * 50)
    musica = tmp_path / "musica"
    sf.write(musica / "Corazón ñ.wav", audio, FS)
    (musica / "dañada.mp3").write_bytes(b"basura" * 500)
    foto = lambda: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in musica.iterdir()}
    antes = foto()
    perfil = "potente" if torch.cuda.is_available() else "basico"
    r = analizar(cfg, perfil_pedido=perfil)
    assert r["analizadas"] == 1 and len(r["errores"]) == 1
    f = Biblioteca(tmp_path / "biblioteca").todas()[0]
    assert ruta_clics(cfg, f).exists() and f["bpm"] == pytest.approx(100, abs=1)
    assert analizar(cfg, perfil_pedido=perfil)["listas"] == 1
    assert foto() == antes
