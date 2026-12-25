"""Motor con canciones sintéticas: posiciones exactas, reglas duras y repetición con semilla."""

import json
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import torch
from conftest import FS, cancion_sintetica

from dj_auto import config, tecnicas
from dj_auto.analisis.beats import DetectorBeats
from dj_auto.analisis.volumen import lufs
from dj_auto.app.evaluar import crear_servidor, resultados
from dj_auto.huella.calcular import calcular, tono
from dj_auto.huella.cancion import Cancion
from dj_auto.motor import medir, mezclar
from dj_auto.motor.estirar import deformar, segmentar

CFG = config.cargar()


def test_volumen_conocido():
    t = np.arange(FS * 5) / FS
    x = np.stack([np.sin(2 * np.pi * 997 * t)] * 2, 1)
    assert lufs(x * 10 ** (-20 / 20), FS) == pytest.approx(-20, abs=0.2)  # referencia de BS.1770: -23 LUFS a -23 dBFS


def test_tono_conocido():
    do_mayor = np.isin(np.arange(12), [0, 2, 4, 5, 7, 9, 11]) * 1.0 + np.isin(np.arange(12), [0, 4, 7]) * 1.0
    assert tono(do_mayor)[:2] == (0, True) and tono(np.roll(do_mayor, 5))[:2] == (5, True)


@pytest.mark.parametrize("bpm_nuevo", [100, 104, 94])
def test_deformar_pone_cada_golpe_en_su_sitio(bpm_nuevo):
    origen = (0.5 + np.arange(33) * 0.6) * FS
    x = np.zeros((2, int(22 * FS)), np.float32)
    golpe = np.sin(2 * np.pi * 900 * np.arange(1500) / FS) * np.exp(-np.arange(1500) / 200)
    for p in origen.astype(int):
        x[:, p: p + 1500] += golpe
    destino = 1000 + np.arange(33) * 60 / bpm_nuevo * FS
    y = deformar(x, origen, destino, 5)
    assert y.shape[1] == round(destino[-1]) - 1000
    for d in destino[1:-1]:
        i = int(d) - 1000
        zona = np.abs(y[0, i - 2000: i + 2000])
        assert abs(np.flatnonzero(zona > 0.3 * zona.max())[0] - 2000) / FS < 0.004


def test_segmentar_respeta_el_error():
    origen = np.arange(65) * 26000.0
    vivo = np.cumsum(np.r_[0, 26000 + 900 * np.sin(np.arange(64) / 5)])
    assert segmentar(origen, origen * 1.03, 200) == [(0, 64)]
    for i, j in segmentar(origen, vivo, 200):
        assert np.abs(np.interp(origen[i:j + 1], [origen[i], origen[j]], [vivo[i], vivo[j]]) - vivo[i:j + 1]).max() <= 200


def test_desfase_de_golpes():
    from dj_auto.huella.calcular import desfase_golpes

    x, t = cancion_sintetica([0.6] * 60)
    for d in (0.012, -0.034):  # -34 ms es un caso real: One More Time
        assert desfase_golpes(x, t - d) - desfase_golpes(x, t) == pytest.approx(d, abs=0.002)


def falsa(nombre, bpm, silencios, semilla, uno=0):
    """Canción de 4 capas con frases cantadas de 6 beats y 2 de silencio. `uno`: en qué beat cae el primer tiempo del compás."""
    beat = 60 / bpm
    x, tiempos = cancion_sintetica([beat] * 263, inicio=0.4)
    n, azar = len(x), np.random.default_rng(semilla)
    voz, bajo = np.zeros(n), np.zeros(n)
    for k in range(0, 256, 8):
        if (k // 8) % 8 in silencios:
            continue
        a, b = int(tiempos[k + 1] * FS), int(tiempos[k + 7] * FS)
        s = np.arange(b - a) / FS
        voz[a:b] = 0.1 * sum(np.sin(2 * np.pi * 220 * h * s) / h for h in (1, 2, 3)) * np.minimum(1, np.minimum(s, s[::-1]) * 50)
    for k, t in enumerate(tiempos[:-1]):
        a, b = int(t * FS), int(tiempos[k + 1] * FS)
        s = np.arange(b - a) / FS
        bajo[a:b] = 0.2 * np.sin(2 * np.pi * 55 * s) * np.minimum(1, np.minimum(s, s[::-1]) * 100)
    dos = lambda y: np.stack([y, y], 1).astype(np.float32)
    capas = np.stack([x * 0.5, dos(bajo), dos(azar.normal(size=n) * 0.002), dos(voz)])
    unos = np.arange(len(tiempos)) % 4 == uno
    c = Cancion(nombre, nombre, "x", True, calcular(capas, tiempos, unos, CFG), None)
    c.__dict__["capas"] = capas
    return c


@pytest.fixture(scope="module")
def pareja():
    return falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2)


@pytest.fixture(scope="module")
def detector():
    perfil = config.elegir_perfil(CFG, "potente" if torch.cuda.is_available() else "basico")
    return DetectorBeats(perfil, config.carpeta(CFG, "modelos"), CFG["beats"])


def test_huella_recupera_lo_conocido(pareja):
    h = pareja[0].huella
    assert h["bpm"] == pytest.approx(96, abs=0.2)
    assert len(h["frases"]) == 28  # 32 bloques menos 4 en silencio
    esperado = h["tiempos"][1]
    assert abs(h["frases"][0, 0] - esperado) < 0.06


CON_LETRA = {"misma palabra"}   # necesita las palabras: se prueba igual en test_palabras.py
CON_TONO = {"fusión con la voz de A"}   # pide notas compatibles: se prueba en test_fusion.py
LEJANAS = {"relevo de bases"}   # solo se usan cuando los tempos no se pueden acercar


@pytest.mark.parametrize("lejos", [False, True])
def test_las_tecnicas_cumplen_las_reglas(pareja, detector, lejos):
    a, b = pareja if not lejos else (pareja[0], falsa("c", 122, (0, 2, 4, 6), 2))
    candidatas, _, m = mezclar.generar(a, b, CFG)
    vistas = {}
    for c in candidatas:
        vistas.setdefault((c.tecnica.nombre, c.largo), c)
    nombres = {t.nombre for t in tecnicas.todas()}
    assert len(nombres) >= 7 and ({n for n, _ in vistas} >= LEJANAS if lejos else {n for n, _ in vistas} == nombres - LEJANAS - CON_LETRA - CON_TONO)
    for c in vistas.values():
        cumple(a, b, c, m, detector)


def cumple(a, b, c, m, detector):  # noqa: F811
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    med = medir.medir(r, a, b, detector, CFG)
    assert not medir.reglas_rotas(med, r, CFG["reglas"]), (c.tecnica.nombre, med)
    # Unión exacta: antes de la transición la salida es A, muestra por muestra
    inicio = int(round(a.huella["tiempos"][max(0, a.huella["frag"][c.i] - 32)] * FS))
    limite = r.inicio - 500
    assert limite > 0
    original = a.capas[:, inicio: inicio + limite].sum(0)
    assert np.abs(med["audio"][:limite] / med["ganancia"] - original).max() < 1e-4, c.tecnica.nombre
    # Después de la rampa solo queda B
    assert np.abs(r.a[:, r.fin + 5 * int(r.beat):]).max() == 0
    return r


def test_b_se_oye_antes_de_entrar_y_en_su_frase(pareja):
    """Lo que pidió el usuario: B suena antes del cambio, sin batería ni bajo y sin pisar la voz de A."""
    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    assert all(m.extra["frase_a"][c.i] >= 0.75 and m.extra["frase_b"][c.j] >= 0.75 for c in candidatas)
    hechas = relevos = 0
    for c in {x.tecnica.nombre: x for x in candidatas if b.huella["frag"][x.j] >= 16}.values():
        r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
        # No basta con que exista: debe oírse. La voz de B suena al menos 3 beats antes de entrar
        antes = slice(r.inicio, r.entrada)
        nivel = medir._db(r.b[3, antes]) > b.huella["voz_umbral"]
        if c.tecnica.nombre != "eco y salida" and any("canta" in x for x in r.notas):
            assert nivel.sum() * 0.01 * FS / r.beat >= 3, c.tecnica.nombre
            relevos += 1
        if c.tecnica.nombre not in ("cambio de bajo", "voz sobre ritmo", "inventada", "fusión por pistas", "fusión con la voz de A"):  # estas mezclan ritmos a propósito
            assert np.abs(r.b[:2, r.inicio: r.entrada - 500]).max() == 0
            assert r.entrada - r.inicio >= 15 * r.beat
        hechas += 1
    assert hechas >= 4 and relevos >= 3


def _buena(pareja):
    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    c = next(c for c in candidatas if c.tecnica.nombre == "eco y salida")
    return c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)


def test_las_reglas_detectan_cada_fallo(pareja, detector):
    """Rompe a propósito una mezcla buena, un fallo cada vez."""
    a, b = pareja
    rotas = lambda r: " ".join(medir.reglas_rotas(medir.medir(r, a, b, detector, CFG), r, CFG["reglas"]))
    base = rotas(_buena(pareja))
    for palabra in ("voces", "bajos", "separados", "clic", "saturación", "salto"):
        assert palabra not in base
    n = int(4 * FS)

    r = _buena(pareja)
    s = np.arange(n) / FS
    tono_ = np.stack([0.3 * np.sin(2 * np.pi * 300 * s)] * 2, 1)
    r.a[3, r.entrada: r.entrada + n] = tono_
    r.b[3, r.entrada: r.entrada + n] = tono_
    assert "voces" in rotas(r)

    r = _buena(pareja)
    r.a[1, r.entrada: r.entrada + n] = np.roll(a.capas[1], 0, 0)[FS: FS + n]
    assert "bajos" in rotas(r)

    r = _buena(pareja)
    r.b_cruda, r.b_golpes = (np.roll(x, int(0.03 * FS), 0) for x in (r.b_cruda, r.b_golpes))
    assert "separados" in rotas(r)

    r = _buena(pareja)
    r.b[2, r.entrada:r.entrada + 1] += 0.9
    assert "clic" in rotas(r)

    r = _buena(pareja)
    r.b[:, r.entrada:] *= 2.5   # de golpe, justo al entrar
    assert "salto" in rotas(r)


def test_misma_semilla_mismo_resultado(pareja, detector):
    corre = lambda s: mezclar.mezclar(*pareja, CFG, detector, "basico", s, cuantas=3)
    x, y = corre(7), corre(7)
    assert [(c.tecnica.nombre, c.i, c.j) for c in x["elegidas"]] == [(c.tecnica.nombre, c.i, c.j) for c in y["elegidas"]]
    assert all(np.array_equal(p.medidas["audio"], q.medidas["audio"]) for p, q in zip(x["elegidas"], y["elegidas"]))


def test_beat_poco_confiable_no_junta_los_dos_ritmos(pareja):
    a, b = pareja
    dudosa = Cancion("a", "a", "x", False, a.huella, None)
    nombres = {c.tecnica.nombre for c in mezclar.generar(dudosa, b, CFG)[0]}
    assert nombres and not nombres & {"cambio de bajo", "voz sobre ritmo", "fusión por pistas", "fusión con la voz de A"}


def test_variedad_baja_al_repetir():
    c = SimpleNamespace(tecnica=SimpleNamespace(nombre="x"), factores={"ritmo": 1.0, "limpieza": 1.0})
    assert mezclar.puntuar(c, ["x"], CFG)[0] < mezclar.puntuar(c, ["y"], CFG)[0]
    assert mezclar.puntuar(c, ["x", *"abcde"], CFG)[0] == mezclar.puntuar(c, [], CFG)[0]


def test_prueba_a_ciegas(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    p = tmp_path / "ev" / "parejas" / "01"
    p.mkdir(parents=True)
    t = np.arange(FS * 2) / FS
    sf.write(p / "nuestra.wav", 0.1 * np.sin(2 * np.pi * 500 * t), FS)
    sf.write(p / "rival.wav", 0.4 * np.sin(2 * np.pi * 500 * t), FS)
    s = crear_servidor(cfg, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{s.server_port}"

    def post(ruta, d):
        r = urllib.request.Request(url + ruta, json.dumps(d).encode(), {"Content-Type": "application/json"})
        return urllib.request.urlopen(r).read().decode()

    try:
        texto = post("/api/turno", {"oyente": "Ana"})
        assert "nuestra" not in texto and "rival" not in texto and "01" not in json.loads(texto)["audios"]
        turno = json.loads(texto)
        # El más fuerte se baja 12 dB para igualar el volumen
        assert min(turno["volumen"]) == pytest.approx(0.25, abs=0.01) and max(turno["volumen"]) == 1
        cual = turno["volumen"].index(1.0)
        assert urllib.request.urlopen(f"{url}/audio/{turno['audios'][cual]}").read() == (p / "nuestra.wav").read_bytes()
        post("/api/votar", {"clave": turno["clave"], "gana": cual, "errores": [{"cual": cual, "segundo": 1.234}]})
        voto = json.loads((tmp_path / "ev" / "votos.jsonl").read_text("utf-8"))
        assert voto["gana"] == "nuestra" and voto["errores"][0] == {"segundo": 1.23, "nota": "", "cual": "nuestra"}
        assert json.loads(post("/api/turno", {"oyente": "Ana"})) == {"quedan": 0}
        assert "1 de 1" in resultados(cfg)
        with pytest.raises(urllib.error.HTTPError):
            post("/api/votar", {"clave": turno["clave"], "gana": 0})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(url + "/audio/mezcla/../votos.jsonl")
    finally:
        s.shutdown()
        s.server_close()


def test_no_pisa_una_sesion_con_opiniones(tmp_path):
    from dj_auto.motor.sesion import carpeta_libre

    votos = tmp_path / "escuchas.jsonl"
    assert carpeta_libre(tmp_path / "x", votos).name == "x"
    votos.write_text('{"sesion": "x"}\n{"sesion": "x__v2"}\n', "utf-8")
    assert carpeta_libre(tmp_path / "x", votos).name == "x__v3"
    assert carpeta_libre(tmp_path / "y", votos).name == "y"


def test_el_anticipo_no_abre_a_mitad_de_una_frase(pareja):
    """Error que marcó el usuario: la voz de B entraba cortada."""
    from dj_auto.tecnicas import base

    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    for c in candidatas:
        k, kb = int(a.huella["frag"][c.i]), int(b.huella["frag"][c.j])
        n = base.beats_anticipo(a, b, c.i, c.j, k, m, CFG)
        if n >= 8:
            break
    assert n >= 8
    origen = base.muestras_beats(a.huella)[k - n] - FS
    total = int(base.muestras_beats(a.huella)[k] - origen) + FS
    t0, antes = b.huella["tiempos"][kb - n], b.huella["frases"]
    try:
        b.huella["frases"] = np.zeros((0, 2))
        libre = base.colocar_b(a, b, c.i, c.j, k, 0, origen, total, m, CFG)
        b.huella["frases"] = np.array([[t0 - 1.0, t0 + 1.0]])
        cortada = base.colocar_b(a, b, c.i, c.j, k, 0, origen, total, m, CFG)
    finally:
        b.huella["frases"] = antes
    resto = slice(0, libre.desde + int(0.9 * FS))
    despues = slice(libre.desde + int(1.2 * FS), None)
    assert np.abs(cortada.cruda[base.VOZ, resto]).max() == 0
    assert np.array_equal(cortada.cruda[base.VOZ, despues], libre.cruda[base.VOZ, despues])
    assert np.array_equal(cortada.cruda[:3], libre.cruda[:3])


def test_momento_hit():
    """Un coro más fuerte que se repite debe salir como momento hit, y el motor debe respetarlo."""
    from dj_auto.huella import ganchos

    azar, n = np.random.default_rng(3), 72
    coro = azar.random((32, 12))
    croma_voz, energia = azar.random((n * 4, 12)), np.full(n * 4, -16.0) + azar.normal(0, 0.3, n * 4)
    silabas = azar.random(n * 16)
    ritmo = azar.random(128)
    for c in (16, 40):
        croma_voz[c * 4: c * 4 + 32] = coro
        silabas[c * 16: c * 16 + 128] = ritmo
        energia[c * 4: c * 4 + 32] += 5
    h = {"compases": np.arange(n) * 4, "voz_beat": np.ones(n * 4), "voz_pasos": silabas, "croma_voz": croma_voz,
         "croma": azar.random((n * 4, 12)), "db": azar.random((n * 4, 4)), "energia": energia,
         "en_seccion": np.arange(n) % 8, "frag_compas": np.arange(n - 2)}
    h |= ganchos.encontrar(h)
    assert {16, 40} <= {int(a) for a, _, _ in h["hits"]}
    entra, sale = ganchos.al_entrar(h, 0), ganchos.al_salir(h, 0)
    assert entra[16] > 0.8 and entra[16] > entra[12] > entra[14]
    assert sale[24] > 0.8 and sale[20] < 0.1  # salir al terminar el coro, nunca a la mitad
    assert np.array_equal(ganchos.al_entrar(h, 16)[:60], ganchos.al_entrar(h, 0)[4:64])


def test_a_se_apaga_poco_a_poco_y_b_entra_con_cuerpo():
    from dj_auto.tecnicas import base

    beat, en = FS // 2, 10 * FS
    cruda = np.random.default_rng(1).normal(0, 0.1, (4, 20 * FS, 2)).astype(np.float32)
    ya = cruda * base.cambio(20 * FS, en, False)
    fin = base.soltar(ya, cruda, en, beat, 0.8, CFG)
    db = lambda x: 10 * np.log10(1e-12 + float((x ** 2).mean()))
    niveles = [db(ya[base.BATERIA, en + k * beat: en + (k + 1) * beat]) for k in range(8)]
    assert all(x > y for x, y in zip(niveles, niveles[1:])) and niveles[0] > -35
    assert np.abs(ya[:, fin:]).max() == 0
    assert np.abs(ya[[base.BAJO, base.VOZ], en:]).max() == 0  # no choca con el bajo ni la voz de B
    yb = cruda * 0.7 * base.cambio(20 * FS, en, True)
    assert base.dar_cuerpo(yb, cruda, en, beat, CFG) == pytest.approx(3.1, abs=0.2)
    yb = cruda * 0.01
    assert base.dar_cuerpo(yb, cruda, en, beat, CFG) <= CFG["motor"]["cuerpo_max_db"]


def test_se_puede_salir_cuando_la_frase_siguiente_apenas_arranca():
    from types import SimpleNamespace

    from dj_auto.tecnicas import base

    h = {"tiempos": np.arange(40) * 0.5, "bpm": 120, "frag": np.array([8, 16, 24]),
         "frases": np.array([[1.0, 3.8], [7.5, 9.0], [10.0, 13.0]])}
    # 4 s: silencio. 8 s: arrancó hace 1 beat. 12 s: lleva 4 beats cantando.
    assert base.salida_posible(h).tolist() == [True, True, False]
    ya = np.ones((4, 20 * FS, 2), np.float32)
    base.callar_arranque(SimpleNamespace(huella=h), ya, 8 * FS, 0.0, 0.5 * FS, CFG)
    assert ya[base.VOZ, : int(7.4 * FS)].min() == 1 and ya[base.VOZ, int(7.5 * FS):].max() == 0
    assert ya[:3].min() == 1


def test_el_loop_tampoco_puede_dejar_un_hueco():
    from types import SimpleNamespace

    med = {"voces_juntas_beats": 0, "bajos_juntos_beats": 0, "separacion_ms": 5, "pico": 0.9, "clics_en": []}
    loop, normal = SimpleNamespace(salto_intencional=True), SimpleNamespace(salto_intencional=False)
    rotas = lambda db, m: medir.reglas_rotas(med | {"salto_db": db}, m, CFG["reglas"])
    assert rotas(22.3, loop) and not rotas(5, loop)
    assert rotas(5, normal) and not rotas(2, normal)


def test_detecta_un_hueco_en_la_transicion():
    m = SimpleNamespace(inicio=4 * FS, fin=8 * FS, beat=FS // 2)
    y = np.full((12 * FS, 2), 0.01)
    assert medir.hueco(y, m, 18) == 0
    y[int(5 * FS): int(5.5 * FS)] = 1e-6
    assert medir.hueco(y, m, 18) == pytest.approx(0.5, abs=0.06)
