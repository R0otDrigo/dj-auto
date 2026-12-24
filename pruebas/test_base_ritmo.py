"""Modo con base con canciones sintéticas: rejilla exacta, frases enteras, reglas medidas y motivos claros."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from conftest import FS
from test_motor import CFG, detector, falsa  # noqa: F401

from dj_auto.audio import ErrorAudio
from dj_auto.motor import base_ritmo as br
from dj_auto.motor import medir


def con_hits(c, *hits):
    c.huella |= {"hits": np.array(hits, float), "coros_seguros": True}
    return c


@pytest.fixture(scope="module")
def canciones():
    return {"base": con_hits(falsa("base", 98, (0, 1, 2, 3), 5), (16, 32, 0.8)),
            "uno": con_hits(falsa("uno", 96, (3,), 1), (16, 32, 0.9), (40, 56, 0.7)),
            "dos": con_hits(falsa("dos", 100, (0,), 2), (18, 30, 0.8), (34, 46, 0.9)),
            "tres": con_hits(falsa("tres", 98, (), 3), (12, 28, 0.9)),
            "lejos": con_hits(falsa("lejos", 128, (), 4), (16, 32, 0.9))}


@pytest.fixture
def biblioteca(canciones, monkeypatch, cfg):
    """Reemplaza la biblioteca real por las canciones de mentira."""
    class Falsa:
        def __init__(self, *_):
            self.fichas = [{"id": k, "ruta": f"Cumbia/{k}.wav" if k == "base" else f"Otro/{k}.wav", "bpm": float(c.huella["bpm"])} for k, c in canciones.items()]

        def generos(self):
            return {"Cumbia": self.fichas[:1], "Otro": self.fichas[1:]}

        def cargar(self, f, bpm=None):
            c = canciones[f["id"]]
            return SimpleNamespace(id=c.id, nombre=c.nombre, genero=c.genero, confiable=True, huella=c.huella, capas=c.capas, soltar=lambda: None)

    monkeypatch.setattr(br, "Biblioteca_DJ", Falsa)
    return cfg


def test_el_tempo_comun_deja_entrar_a_mas_canciones():
    bpm, entran, _ = br.elegir_tempo(96, [94, 102, 130, 190], 0.075)
    assert entran == 3 and 94.5 < bpm < 101          # 130 no cabe; 190 se cuenta a la mitad
    r = br.cambios(96, [48, 96, 190])[0]
    assert r[:2] == pytest.approx([0, 0]) and r[2] == pytest.approx(96 / 95 - 1)


def test_la_vuelta_no_tiene_costuras(canciones):
    """Con la base repetida, cada compás es igual al del original y no aparece ningún clic."""
    c, beat = canciones["base"], 27000
    loop = br.colocar(c, 15, 15 + 18, beat, 0, CFG)[:2]
    y = br.tender(loop, beat, [0, 1, 2, 3, 0, 1, 0])
    assert y.shape[1] == 7 * 4 * beat
    seguido = slice(0, 4 * 4 * beat - br.ANTES)
    assert np.abs(y[:, seguido] - loop[:, beat: beat + 16 * beat - br.ANTES]).max() < 1e-5   # sin cortes, es el audio tal cual
    cruces = [k * 4 * beat - br.ANTES + br.CRUCE // 2 for k in (4, 6)]
    assert medir.clics(y.sum(0), cruces) == []
    roto = y.sum(0).copy()
    roto[cruces[0]:] *= -0.2
    roto[cruces[0]] += 0.8
    assert medir.clics(roto, cruces) != []


def test_solo_entran_frases_completas(canciones):
    c = canciones["uno"]
    tramos, _ = br.tramos_cancion(c, 98, 16, CFG)
    assert tramos
    frases = np.interp(c.huella["frases"], c.huella["tiempos"], np.arange(len(c.huella["tiempos"])))
    for p in tramos:
        assert np.abs(frases[:, 0] - p.beat - p.entra).min() < 1e-6 and np.abs(frases[:, 1] - p.beat - p.sale).min() < 1e-6
        assert p.canta >= CFG["con_base"]["canta_minimo"] and p.estirado <= CFG["reglas"]["tempo_max"]
    # Una sola frase que cubre todo no se puede cortar: se descarta y se dice por qué
    antes = c.huella["frases"]
    try:
        c.huella["frases"] = np.array([[1.0, c.huella["duracion"] - 1]])
        assert br.tramos_cancion(c, 98, 16, CFG) == ([], "ningún coro empieza y termina con frases completas")
    finally:
        c.huella["frases"] = antes


@pytest.mark.parametrize("sale, entra", [(47.0, 0.5), (50.0, -1.0), (52.5, -3.5), (54.0, -8.0)])
def test_entre_canciones_nadie_pisa_a_nadie(sale, entra):
    ps = [SimpleNamespace(largo=48, entra=e, sale=s, inicio=0, musica=0) for e, s in ((0.0, sale), (entra, 47.0))]
    fin = br.planear(ps, CFG["con_base"])
    a, b = ps
    assert a.inicio == 16 and (b.inicio - a.inicio) % 4 == 0 and fin == b.inicio + 48
    assert a.inicio + a.sale < b.inicio + b.entra
    assert a.inicio + 48 <= b.musica <= b.inicio


def test_transpone_solo_lo_necesario():
    azar = np.random.default_rng(1)
    acorde = np.isin(np.arange(12), (0, 4, 7)) + 0.1 * azar.random(12)
    tramo = lambda g: SimpleNamespace(croma=np.roll(acorde, g), cancion=SimpleNamespace(huella={"tono": np.array([g % 12, 1])}), semitonos=0)
    iguales = [tramo(0), tramo(0), tramo(0)]
    br.afinar(iguales, 2, 0.1)
    assert [p.semitonos for p in iguales] == [0, 0, 0]
    vecinas = [tramo(0), tramo(1)]
    br.afinar(vecinas, 2, 0.1)
    assert abs(vecinas[0].semitonos - vecinas[1].semitonos) == 1 and max(abs(p.semitonos) for p in vecinas) <= 2


def test_edit_completo_cumple_lo_medido(biblioteca, detector, tmp_path):  # noqa: F811
    ruta, r = br.crear_edit(biblioteca, "cumbia", ["uno", "dos", "tres", "lejos"], 12, 3, tmp_path / "edit.wav", "basico" if detector.modelo.device == "cpu" else None,
                            avisar=lambda *_: None, detector=detector)
    m = r["medidas"]
    assert ruta.exists() and sf.info(ruta).subtype == "PCM_16" and json.loads(ruta.with_suffix(".json").read_text("utf-8"))["semilla"] == 3
    assert len(r["canciones"]) == 3 and [d["nombre"] for d in r["descartadas"]] == ["lejos"] and "128 BPM" in r["descartadas"][0]["motivo"]
    assert r["base"]["nombre"] == "base" and m["voces_juntas_beats"] == 0 and m["bajos_juntos_beats"] <= 0.5
    assert m["separacion_ms"] <= 20 and m["estirado"] <= 0.08 and m["pico"] < 1 and m["clics_en"] == [] and m["silencio_final"]
    assert all(abs(x) <= 3 for x in m["saltos_db"]) and all(abs(c["semitonos"]) <= 2 for c in r["canciones"])
    x, _ = sf.read(ruta)
    assert len(x) / FS == pytest.approx(r["duracion_s"], abs=0.1)
    # Los golpes de la base caen en la rejilla durante todo el edit
    beat = 60 / r["bpm"]
    d, claridad = br.medir.ataques(x.astype(np.float32), np.arange(1, int(len(x) / FS / beat) - 10) * beat)
    assert abs(d) < 0.012 and claridad > 0.5


def test_un_respiro_sin_nada_encima_no_deja_hueco(biblioteca, detector, tmp_path):  # noqa: F811
    """Fallo real: con el intro de pura batería, callarla un beat antes de entrar dejaba 0,4 s de silencio."""
    for semilla in (1, 2, 3):
        _, r = br.crear_edit(biblioteca, "cumbia", ["uno", "tres"], 8, semilla, tmp_path / "h.wav", avisar=lambda *_: None, detector=detector)
        m = r["medidas"]
        assert m["hueco_s"] <= CFG["reglas"]["hueco_s"] and m["hueco_intro_s"] <= max(CFG["reglas"]["hueco_s"], m["hueco_propio_s"] + 0.05)


def test_las_medidas_detectan_cada_fallo(canciones):
    """Rompe a propósito un edit de mentira, un fallo cada vez."""
    beat, azar = 27000, np.random.default_rng(1)
    x = np.repeat(0.1 * azar.normal(size=(64 * beat, 1)), 2, 1).astype(np.float32)
    ps = [SimpleNamespace(inicio=i, musica=i, largo=20, separacion=5.0, estirado=0.02) for i in (16, 40)]
    nadie, canta = np.zeros(9000, bool), np.zeros(9000, bool)
    canta[3000:3400] = True
    rotas = lambda y=x, voces=(nadie, canta), bajos=(nadie, nadie), cortadas=(): " ".join(br.medidas(y, ps, list(voces), list(bajos), [30 * beat], list(cortadas), x[:16 * beat], 60, beat, CFG)["rotas"])
    assert rotas() == ""
    assert "voces" in rotas(voces=(canta, canta)) and "bajos" in rotas(bajos=(canta, canta)) and "se corta la voz de uno" in rotas(cortadas=["uno"])
    y = x.copy(); y[40 * beat:] *= 2
    assert "salto" in rotas(y)
    y = x.copy(); y[30 * beat: 31 * beat] = 0
    assert "hueco" in rotas(y)
    y = x.copy(); y[8 * beat: 9 * beat] = 0
    assert "intro" in rotas(y)
    y = x.copy(); y[28 * beat: 32 * beat] *= 0.4
    assert "vacío" in rotas(y)
    y = x.copy(); y[30 * beat] += 3
    assert "clic" in rotas(y) and "saturación" in rotas(y)


def test_la_rejilla_sigue_a_un_baterista(canciones):
    """Si los golpes se corren poco a poco respecto a los beats, la rejilla ajustada los encuentra."""
    c = canciones["base"]
    t = c.huella["tiempos"]
    corridos = t + 0.02 * np.sin(np.arange(len(t)) / 6)
    otra = SimpleNamespace(huella={"tiempos": corridos}, capas=c.capas)
    antes, despues = np.abs(corridos - t)[8:-8], np.abs(br.seguir_golpes(otra) - t)[8:-8]
    assert np.percentile(antes, 90) > 0.018 and np.percentile(despues, 90) < 0.008


def test_misma_semilla_mismo_edit(biblioteca, detector, tmp_path):  # noqa: F811
    hace = lambda n, s: sf.read(br.crear_edit(biblioteca, "cumbia", ["uno", "dos"], 8, s, tmp_path / f"{n}.wav", avisar=lambda *_: None, detector=detector)[0])[0]
    assert np.array_equal(hace("a", 5), hace("b", 5))


def test_fuera_de_beat_se_descarta(biblioteca, detector, tmp_path, monkeypatch):  # noqa: F811
    """Corre 45 ms una canción a propósito: no puede llegar al edit."""
    original = br.colocar

    def corrida(c, *resto, **mas):
        y = original(c, *resto, **mas)
        return np.roll(y, int(0.045 * FS), 1) if c.nombre == "dos" else y

    monkeypatch.setattr(br, "colocar", corrida)
    with pytest.raises(br.ErrorEdit, match="Queda 1 canción") as e:
        br.crear_edit(biblioteca, "cumbia", ["uno", "dos"], 8, 1, tmp_path / "x.wav", avisar=lambda *_: None, detector=detector)
    assert e.value.descartadas[0]["nombre"] == "dos" and "ms de la base" in e.value.descartadas[0]["motivo"]
    assert not (tmp_path / "x.wav").exists()


def test_errores_claros(biblioteca):
    pide = lambda *a, **k: br.crear_edit(biblioteca, *a, avisar=lambda *_: None, detector=object(), **k)
    with pytest.raises(br.ErrorEdit, match="Queda 1 canción"):
        pide("cumbia", ["uno", "lejos"])
    with pytest.raises(br.ErrorEdit, match="de 2 a 6"):
        pide("cumbia", ["uno", "uno"])
    with pytest.raises(br.ErrorEdit, match="No conozco ese ritmo"):
        pide("polka", ["uno", "dos"])
    with pytest.raises(br.ErrorEdit, match="No hay canciones de salsa"):
        pide("salsa", ["uno", "dos"])
    with pytest.raises(br.ErrorEdit, match="de 4 a 32"):
        pide("cumbia", ["uno", "dos"], compases=80)


def test_sin_ffmpeg_queda_el_wav(cfg, tmp_path, monkeypatch):
    def falta():
        raise ErrorAudio("No encuentro FFmpeg")

    monkeypatch.setattr(br, "buscar_ffmpeg", falta)
    ruta, archivos, aviso = br.exportar(np.zeros((FS, 2), np.float32), tmp_path / "e.mp3", ["mp3"], cfg)
    assert ruta == tmp_path / "e.wav" and archivos == [str(ruta)] and "FFmpeg" in aviso


def test_exporta_para_compartir(cfg, tmp_path):
    from dj_auto import audio

    try:
        audio.buscar_ffmpeg()
    except ErrorAudio:
        pytest.skip("sin FFmpeg")
    x = np.repeat(0.3 * np.sin(np.arange(2 * FS) * 0.05)[:, None], 2, 1).astype(np.float32)
    ruta, archivos, aviso = br.exportar(x, tmp_path / "e.m4a", ["mp3"], cfg)
    assert aviso == "" and ruta.suffix == ".m4a" and len(archivos) == 3
    for f in archivos:
        assert len(audio.leer(tmp_path / f)) == pytest.approx(2 * FS, abs=0.1 * FS)


def test_el_comando_pasa_lo_pedido(monkeypatch):
    from dj_auto import cli

    visto = []
    monkeypatch.setattr(br, "crear_edit", lambda cfg, *a: visto.append(a))
    monkeypatch.setattr("sys.argv", ["dj-auto", "base", "dembow", "Gasolina", "Dile", "--compases", "8", "--salida", "x.mp3"])
    cli.main()
    assert visto == [("dembow", ["Gasolina", "Dile"], 8, 1, "x.mp3", None)]
