"""Lo que se dibuja en vivo: por dónde va cada canción durante un cambio, y la onda de sus instrumentos."""

import base64
import io
import json
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from conftest import FS
from test_motor import CFG, pareja  # noqa: F401

from dj_auto import canal
from dj_auto.analisis.capas import CAPAS
from dj_auto.motor import mezclar, ondas
from dj_auto.motor.dj import Paso, unir
from dj_auto.tecnicas.base import muestras_beats


def test_cada_tecnica_dice_por_donde_va_cada_cancion(pareja):  # noqa: F811
    """Contra la rejilla con que de verdad se armó el audio, que el mapa no conoce. 96 y 100 BPM: las dos se estiran."""
    a, b = pareja
    vistas = {}
    for x, y in ((a, b), (b, a)):
        cs, _, m = mezclar.generar(x, y, CFG)
        for c in cs:
            if (y.id, c.tecnica.nombre) in vistas:
                continue
            r = c.tecnica.render(x, y, c.i, c.j, c.largo, m, CFG)
            c.medidas = {"inicio": r.inicio, "entrada": r.entrada, "fin": r.fin}
            origen = int(round(muestras_beats(x.huella)[max(0, int(x.huella["frag"][c.i]) - CFG["motor"]["antes_beats"])]))
            paso = Paso(y, c, None, origen, *unir(r, y.capas.sum(0), r.a.shape[1]), 0.0)
            ma, mb = ondas.mapas(x, paso, CFG["motor"])
            sale, cancion = np.asarray(r.colocada.destino), np.asarray(r.colocada.origen)
            suena = (sale >= r.inicio) & (sale <= paso.union)
            vistas[y.id, c.tecnica.nombre] = max(abs(mb.en(s) - o) for s, o in zip(sale[suena], cancion[suena])) / FS
            assert ma.en(0) == pytest.approx(origen, abs=2) and mb.en(paso.union) == pytest.approx(paso.sigue, abs=2)
            en = np.array([[k.en(s) for s in range(0, paso.union, FS // 2)] for k in (ma, mb)])
            assert (np.diff(en, axis=1) > 0.4 * FS).all() and (np.diff(en, axis=1) < 0.6 * FS).all()     # nunca salta ni va hacia atrás
    assert len({k[1] for k in vistas}) >= 4 and max(vistas.values()) < 0.03, vistas


def test_si_falta_un_dato_igual_hay_mapa():
    a = SimpleNamespace(huella={})
    paso = SimpleNamespace(b=a, origen=1000, union=5000, sigue=9000, candidata=None)
    ma, mb = ondas.mapas(a, paso, CFG["motor"])
    assert ma.en(500) == 1500 and mb.en(4000) == 8000 and mb.velocidad(3) == 1


def test_los_platos_de_un_cambio():
    ma, mb = ondas.Mapa([0], [100 * FS]), ondas.Mapa([0, 10 * FS], [30 * FS, 41 * FS])
    ver = lambda s: ondas.platos({"id": "a"}, {"id": "b"}, ma, mb, s * FS, 4 * FS, 8 * FS, 200.0, 180.0)
    antes, durante, despues = ver(1), ver(5), ver(9)
    assert [p["papel"] for p in antes] == ["suena", "sigue"] and antes[1]["posicion"] == pytest.approx(34.4) and antes[1]["velocidad"] == 0
    assert [(p["id"], p["papel"], p["posicion"], p["velocidad"]) for p in durante] == [("a", "sale", 105.0, 1.0), ("b", "entra", 35.5, 1.1)]
    pronto = ondas.platos({"id": "a"}, {"id": "b"}, ma, ondas.Mapa([0], [-9 * FS]), 5 * FS, 4 * FS, 8 * FS, 200.0, 180.0)[1]
    assert (pronto["posicion"], pronto["velocidad"]) == (0, 0)          # todavía no llega a su comienzo
    assert [(p["id"], p["papel"]) for p in despues] == [("b", "suena")] and despues[0]["duracion"] == 180


@pytest.fixture
def cancion(tmp_path):
    """2,5 s de cuatro pistas: cada una suena fuerte en un medio segundo distinto. La batería es la más fuerte."""
    (tmp_path / "c1" / "capas").mkdir(parents=True)
    for k, c in enumerate(CAPAS):
        x = np.zeros((int(2.5 * FS), 2), np.float32)
        x[k * FS // 2: (k + 1) * FS // 2, 1] = -0.8 / (k + 1)
        sf.write(tmp_path / "c1" / "capas" / f"{c}.flac", x, FS, subtype="PCM_24")
    return tmp_path / "c1"


def test_la_onda_tiene_el_pico_de_cada_tramo_y_no_se_recalcula(cancion, monkeypatch):
    y = ondas.calcular(cancion)
    assert y.shape == (4, 125) and y.dtype == np.uint8
    for k in range(4):
        fuerte = np.flatnonzero(y[k])
        assert fuerte[0] == 25 * k and fuerte[-1] == 25 * k + 24 and y[k].max() == round(255 / (k + 1))   # misma escala para las cuatro
    monkeypatch.setattr(ondas, "_picos", lambda *_: pytest.fail("ya estaba calculada"))
    assert np.array_equal(ondas.calcular(cancion), y)
    monkeypatch.undo()
    (cancion / "onda.npz").write_bytes(b"a medias")          # se rehace sola
    assert np.array_equal(ondas.calcular(cancion), y)
    sf.write(cancion / "capas" / "bateria.flac", np.zeros((int(2.5 * FS), 2), np.float32), FS)      # la canción se separó otra vez
    assert ondas.calcular(cancion)[0].max() == 0
    assert not list(cancion.glob("*.tmp"))


def test_los_pedidos_van_de_a_uno_y_no_se_repiten(cancion, monkeypatch):
    sucesos, veces, sigue, original = [], [], threading.Event(), ondas.calcular
    monkeypatch.setattr(ondas, "calcular", lambda *a: (veces.append(a[0]), sigue.wait(5), original(*a))[-1])
    o = ondas.Ondas(lambda ev, **d: sucesos.append(d | {"evento": ev}), {"c1": cancion, "rota": cancion / "nada"}.get, lambda id: [0.5, 2.12345])
    t = time.perf_counter()
    for id in ("c1", "c1", "c1", "no existe", "rota"):
        o.pedir(id)
    assert time.perf_counter() - t < 0.5 and not sucesos      # pedir no espera
    sigue.set()
    limite = time.perf_counter() + 10
    while len(sucesos) < 3 and time.perf_counter() < limite:
        time.sleep(0.01)
    assert [(s["id"], s["n"]) for s in sucesos] == [("c1", 125), ("no existe", 0), ("rota", 0)] and len(veces) == 2
    s = json.loads(json.dumps(sucesos[0]))
    assert s["evento"] == "onda" and s["paso_s"] == 0.02 and s["unos"] == [0.5, 2.123]
    assert np.array_equal(np.stack([np.frombuffer(base64.b64decode(s["capas"][c]), np.uint8) for c in CAPAS]), original(cancion))
    o.cerrar()
    o.hilo.join(5)
    assert not o.hilo.is_alive()


def test_adelanta_las_ondas_solo_cuando_no_suena_nada(cancion, monkeypatch):
    sucesos, hechas, suena, vieja = [], [], threading.Event(), ondas.calcular
    monkeypatch.setattr(ondas, "calcular", lambda c, seguir=None: (vieja(c, seguir), hechas.append(c))[0])
    suena.set()
    o = ondas.Ondas(lambda ev, **d: sucesos.append(d), {"c1": cancion}.get, lambda id: [], lambda: not suena.is_set())
    o.adelantar(["no existe", "c1"])
    time.sleep(1.5)
    assert not hechas                         # con música, espera
    o.pedir("c1")                             # un pedido no espera a nadie
    limite = time.perf_counter() + 10
    while not sucesos and time.perf_counter() < limite:
        time.sleep(0.01)
    assert sucesos[0]["n"] == 125 and len(hechas) == 1
    suena.clear()
    while len(hechas) < 2 and time.perf_counter() < limite:
        time.sleep(0.01)
    assert len(hechas) == 2 and len(sucesos) == 1      # adelantar no manda nada a la ventana
    o.cerrar()
    o.hilo.join(5)
    assert not o.hilo.is_alive()


def test_el_canal_aguanta_una_onda_larga():
    salida = io.StringIO()
    c = canal.Canal(salida)
    larga = base64.b64encode(np.random.default_rng(1).integers(0, 256, 60_000, np.uint8).tobytes()).decode()      # 20 minutos
    c("onda", capas={k: larga for k in CAPAS})
    c("estado", fase="sonando")
    c.vaciar(5)
    lineas = [json.loads(x) for x in salida.getvalue().splitlines()]
    assert {x["evento"] for x in lineas} == {"onda", "estado"} and next(x for x in lineas if x["evento"] == "onda")["capas"]["voz"] == larga
