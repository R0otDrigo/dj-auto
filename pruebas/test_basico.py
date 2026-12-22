"""Lectura, correcciones, clics, fichas y página. No necesita modelo ni GPU."""

import json
import threading
import urllib.error
import urllib.request

import numpy as np
import pytest
import soundfile as sf
from conftest import FS, cancion_sintetica

from dj_auto import audio as au
from dj_auto.analisis import clics, correccion
from dj_auto.analisis.beats import Beats, confianzas, refinar
from dj_auto.ficha import Biblioteca
from dj_auto.proceso import generar_clics
from dj_auto.revision import crear_servidor

T = np.arange(16) * 0.5
U = np.arange(16) % 4 == 0


def test_lee_mono_con_tildes(tmp_path):
    ruta = tmp_path / "Canción ñandú – corazón.wav"
    sf.write(ruta, 0.5 * np.sin(np.arange(FS) / 20), FS)
    assert au.leer(ruta).shape == (FS, 2)


@pytest.mark.parametrize("contenido", [b"", b"esto no es audio" * 100])
def test_archivo_danado(tmp_path, contenido):
    ruta = tmp_path / "malo.mp3"
    ruta.write_bytes(contenido)
    with pytest.raises(au.ErrorAudio):
        au.leer(ruta)


def test_muy_corto_y_silencio(tmp_path):
    ruta = tmp_path / "corto.wav"
    sf.write(ruta, np.ones(FS) * 0.3, FS)
    with pytest.raises(au.ErrorAudio, match="mínimo"):
        au.leer(ruta, duracion_minima_s=20)
    sf.write(ruta, np.zeros(FS), FS)
    with pytest.raises(au.ErrorAudio, match="silencio"):
        au.leer(ruta)


def test_correcciones():
    t, u = correccion.aplicar(T, U, [{"tipo": "mover_uno", "beats": 1}])
    assert np.flatnonzero(u).tolist() == [1, 5, 9, 13]
    t, u = correccion.aplicar(T, U, [{"tipo": "uno", "t": 4.9, "solo_desde": True}])
    assert np.flatnonzero(u).tolist() == [0, 4, 8, 10, 14]
    t, u = correccion.aplicar(T, U, [{"tipo": "doble"}])
    assert len(t) == 31 and np.allclose(np.diff(t), 0.25) and u[8]
    t, u = correccion.aplicar(T, U, [{"tipo": "mitad"}])
    assert np.allclose(np.diff(t), 1) and np.flatnonzero(u).tolist() == [0, 4]
    t, u = correccion.aplicar(T, U, [{"tipo": "desfase", "ms": -10}])
    assert len(t) == len(u) == 15 and t[0] == pytest.approx(0.49)
    assert T[0] == 0 and U[0]  # el original no cambia


def test_toques_con_pulso_humano():
    toques = 1.2 + np.arange(12) * 0.6 + np.random.default_rng(0).normal(0, 0.015, 12)
    t, u = correccion.aplicar([], [], [{"tipo": "toques", "tiempos": toques.tolist()}], duracion=30)
    assert 60 / np.median(np.diff(t)) == pytest.approx(100, abs=1)
    assert abs(t[u] - 1.2).min() < 0.03
    with pytest.raises(ValueError):
        correccion.rejilla_desde_toques([1, 2, 3], 30)


def test_refinar_y_confianza(cfg):
    reales = 1 + np.arange(40) * 0.507
    cuadros = np.arange(1200) / 50
    # Pico simétrico conocido, de forma que la probabilidad sea una campana
    prob = np.clip(sum(0.95 * np.exp(-(((cuadros - r) / 0.02) ** 2)) for r in reales), 1e-6, 1 - 1e-6)
    logits = np.log(prob / (1 - prob))
    gruesos = np.round(reales * 50) / 50
    assert np.abs(refinar(gruesos, logits) - reales).max() < 0.003
    unos = np.arange(40) % 4 == 0
    buena = confianzas(gruesos, unos, logits, logits, cfg["beats"])
    azar = np.sort(np.random.default_rng(0).uniform(1, 21, 40))
    mala = confianzas(azar, np.random.default_rng(0).random(40) < 0.25, logits, logits, cfg["beats"])
    assert min(buena) > 0.7 and max(mala) < 0.6


def test_clics_en_su_muestra(cfg):
    x = clics.mezclar(np.zeros((FS * 2, 2), np.float32), [0.5, 1.0], [True, False], cfg["clics"], FS)
    activos = np.flatnonzero(np.abs(x[:, 0]) > 0.01)
    assert abs(activos[0] - FS // 2) <= 2
    hz = [np.argmax(np.abs(np.fft.rfft(x[i: i + 1323, 0], FS))) for i in (FS // 2, FS)]
    assert hz[0] == pytest.approx(2000, abs=60) and hz[1] == pytest.approx(1000, abs=60)


@pytest.fixture
def servidor(cfg, tmp_path):
    audio, tiempos = cancion_sintetica([0.6] * 40)
    sf.write(tmp_path / "musica" / "Mi canción.wav", audio, FS)
    b = Biblioteca(tmp_path / "biblioteca")
    b.guardar("abc123", "Mi canción.wav", len(audio) / FS, "x",
              Beats(tiempos, np.arange(41) % 4 == 0, 0.9, 0.9), 1)
    generar_clics(cfg, b.leer("abc123"))
    s = crear_servidor(cfg, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", b
    s.shutdown()
    s.server_close()


def pedir(url, datos=None, **cabeceras):
    cuerpo = json.dumps(datos).encode() if datos else None
    cabeceras = {"Content-Type": "application/json", **cabeceras}
    return urllib.request.urlopen(urllib.request.Request(url, cuerpo, cabeceras))


def test_pagina_vota_corrige_y_deshace(servidor):
    url, b = servidor
    enviar = lambda **d: json.load(pedir(url + "/api/cambiar", {"id": "abc123", **d}))
    assert enviar(accion="votar", veredicto="bien")["veredicto"] == "bien"
    r = enviar(accion="corregir", operacion={"tipo": "mover_uno", "beats": 1})
    assert r["veredicto"] == "mal" and r["unos"][:3] == [0, 1, 0]
    assert b.leer("abc123")["unos"][0] == 1  # el automático se conserva
    r = enviar(accion="deshacer")
    assert r["veredicto"] is None and r["correcciones"] == 0
    with pytest.raises(urllib.error.HTTPError) as e:
        enviar(accion="corregir", operacion={"tipo": "inventada"})
    assert e.value.code == 400 and b.leer("abc123")["correcciones"] == []


def test_pagina_audio_por_partes_y_solo_local(servidor):
    url, _ = servidor
    with pedir(url + "/audio/abc123", Range="bytes=100-199") as r:
        assert r.status == 206 and len(r.read()) == 100
    with pytest.raises(urllib.error.HTTPError) as e:
        pedir(url + "/api/canciones", Host="otra-pagina.com")
    assert e.value.code == 403


def test_reanalizar_conserva_correcciones(servidor):
    _, b = servidor
    b.corregir("abc123", [{"tipo": "mitad"}], "mal")
    b.guardar("abc123", "Mi canción.wav", 25, "otro", Beats(T, U, 0.8, 0.8), 1)
    f = b.leer("abc123")
    assert f["correcciones"] == [{"tipo": "mitad"}] and f["veredicto"] is None
