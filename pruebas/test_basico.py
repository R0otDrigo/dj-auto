"""Lectura, correcciones, clics, fichas y página. No necesita modelo ni GPU."""

import os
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
from dj_auto.analisis.beats import Beats, refinar
from dj_auto.analisis.decodificar import decodificar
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
    raro = np.isin(np.arange(16), [0, 4, 6, 10, 14])  # un compás real de 2 tiempos
    _, u = correccion.aplicar(T, raro, [{"tipo": "mover_uno", "beats": 1}])
    assert np.flatnonzero(u).tolist() == [1, 5, 7, 11, 15]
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


def logits_de(posiciones, total, altura=0.95):
    """Picos simétricos de probabilidad en segundos conocidos."""
    cuadros = np.arange(total) / 50
    prob = sum((altura * np.exp(-(((cuadros - r) / 0.02) ** 2)) for r in posiciones), np.zeros(total))
    prob = np.clip(prob, 1e-6, 1 - 1e-6)
    return np.log(prob / (1 - prob))


def test_refinar():
    reales = 1 + np.arange(40) * 0.507
    gruesos = np.round(reales * 50) / 50
    assert np.abs(refinar(gruesos, logits_de(reales, 1200)) - reales).max() < 0.003


def decodificar_picos(beats, unos, total, cfg):
    return decodificar(logits_de(beats, total), logits_de(unos, total),
                       np.round(np.array(beats) * 50), np.round(np.array(unos) * 50), 50, cfg["beats"])


def test_decodifica_tramo_doble_y_uno_cada_dos(cfg):
    """El modelo duplica el pulso en un tramo y marca unos falsos en el tercer beat."""
    reales = 1 + np.arange(80) * 0.6
    extra = reales[30:50] + 0.3
    falsos = reales[2::4][::2]
    b, u, c_beat, c_uno = decodificar_picos(np.sort(np.r_[reales, extra]), np.sort(np.r_[reales[::4], falsos]), 2600, cfg)
    assert len(b) == 80 and np.abs(b / 50 - reales).max() <= 0.011
    assert np.flatnonzero(u).tolist() == list(range(0, 80, 4))
    assert 0.6 < c_uno < c_beat < 1


def test_decodifica_cambio_real_de_compas(cfg):
    """Un compás real de 2 tiempos debe respetarse si después la cuenta nueva se mantiene."""
    reales = 1 + np.arange(82) * 0.6
    indices = list(range(0, 40, 4)) + list(range(42, 82, 4))
    b, u, _, c_uno = decodificar_picos(reales, reales[indices], 2700, cfg)
    assert np.flatnonzero(u).tolist() == [*range(0, 41, 4), *range(42, 82, 4)] or np.flatnonzero(u).tolist() == indices
    assert c_uno > 0.95


def test_uno_ambiguo_sale_dudoso(cfg):
    """Un "uno" cada 2 beats con la misma fuerza no permite saber cuál es el verdadero."""
    reales = 1 + np.arange(80) * 0.6
    _, _, c_beat, c_uno = decodificar_picos(reales, reales[::2], 2600, cfg)
    assert c_beat > 0.95 and c_uno < cfg["beats"]["confianza_minima"]


def test_confianza_baja_sin_ritmo(cfg):
    azar = np.random.default_rng(0)
    t = np.sort(azar.uniform(1, 45, 80))
    _, _, c_beat, c_uno = decodificar_picos(t, t[azar.random(80) < 0.25], 2400, cfg)
    assert max(c_beat, c_uno) < 0.6


def test_mapa_tempo_sin_vacios():
    b = Beats(np.cumsum([0.3, 0.6] * 20), np.zeros(40, bool), 1, 1)
    assert np.isfinite(b.mapa_tempo()).all() and np.isfinite(b.bpm)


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
    f = b.leer("abc123")
    b.guardar("abc123", "Mi canción.wav", 25, "otro", Beats(np.array(f["tiempos"]), np.array(f["unos"], bool), 1, 1), 1)
    assert b.leer("abc123")["veredicto"] == "mal"  # mismos beats, mismo voto
    b.guardar("abc123", "Mi canción.wav", 25, "otro", Beats(T, U, 0.8, 0.8), 1)
    f = b.leer("abc123")
    assert f["correcciones"] == [{"tipo": "mitad"}] and f["veredicto"] is None


def test_audio_con_tildes_y_sin_salir_de_la_carpeta(tmp_path):
    import threading
    import urllib.error
    import urllib.request
    from urllib.parse import quote

    from dj_auto.app import evaluar

    cfg = {"rutas": {k: str(tmp_path / k) for k in ("evaluacion", "salidas")}}
    sesion = tmp_path / "salidas" / "mezclas" / "Cariñito__Tiburón"
    sesion.mkdir(parents=True)
    (sesion / "1.wav").write_bytes(b"hola")
    (tmp_path / "salidas" / "secreto.wav").write_bytes(b"no")
    s = evaluar.crear_servidor(cfg, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_port}/audio/mezcla/"
    try:
        assert urllib.request.urlopen(base + quote("Cariñito__Tiburón/1.wav")).read() == b"hola"
        for mala in ("%2E%2E/secreto.wav", "..%2Fsecreto.wav", "..%5Csecreto.wav/1.wav"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(base + mala)
    finally:
        s.shutdown()
        s.server_close()


def test_cada_tipo_de_proceso_guarda_su_propia_cache_de_numba():
    from dj_auto import cache_propia

    e = {"NUMBA_CACHE_DIR": "raiz"}
    cache_propia(e, ["python", "-X", "utf8", "-m", "dj_auto.motor.servicio"])
    motor = e["NUMBA_CACHE_DIR"]
    cache_propia(e, ["python", "-m", "dj_auto.app.agregar"])      # lo abre el otro: hereda su entorno
    assert motor != e["NUMBA_CACHE_DIR"] and os.path.dirname(motor) == os.path.dirname(e["NUMBA_CACHE_DIR"]) == "raiz"
    vacio = {}
    cache_propia(vacio, ["python"])
    assert vacio == {}
