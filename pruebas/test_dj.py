"""Sesión continua con canciones sintéticas: sin saltos en las uniones, con beat parejo y atendiendo pedidos."""

import copy
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import FS
from test_motor import CFG, detector, falsa  # noqa: F401

from dj_auto import config, tecnicas
from dj_auto.huella import ganchos
from dj_auto.motor import dj as dj_mod
from dj_auto.motor import aprender, gusto
from dj_auto.motor.dj import DJ, Estado, Pedido


class BibliotecaFalsa:
    def __init__(self, canciones):
        self.canciones = canciones
        self.listas = {(c.id, "[]"): c for c in canciones}
        self.fichas = [{"id": c.id, "bpm": float(c.huella["bpm"]), "g": c.genero} for c in canciones]

    def generos(self):
        g = {}
        for f in self.fichas:
            g.setdefault(f["g"], []).append(f)
        return g

    def pedir(self, texto):
        g = self.generos()
        if texto in g:
            return g[texto], texto
        f = next(f for f in self.fichas if f["id"] == texto)
        return [f], f["g"]

    def cargar(self, ficha, bpm=None):
        return self.listas[ficha["id"], "[]"]

    def soltar(self, salvo):
        pass


@pytest.fixture(scope="module")
def sesion(detector):  # noqa: F811
    cfg = copy.deepcopy(CFG)
    cfg["dj"] |= {"minimo_s": 30, "maximo_s": 70, "resto_b_s": 60, "opciones": 1, "ritmo": None}
    canciones = [falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2), falsa("c", 98, (1, 5), 3), falsa("d", 97, (2, 4), 4)]
    for c, g in zip(canciones, "xxxy"):
        c.genero = g
    dj = DJ.__new__(DJ)
    dj.cfg, dj.detector, dj.avisar, dj.bib = cfg, detector, lambda *_: None, BibliotecaFalsa(canciones)
    dj.azar, dj.historial, dj.tocadas, dj.rechazos = np.random.default_rng(1), [], [], 0
    return dj.tocar("x", 2.5, [Pedido(60, "y")]), {c.nombre: c for c in canciones}


def test_no_repite_y_atiende_el_pedido(sesion):
    r, canciones = sesion
    nombres = [c["nombre"] for c in r["canciones"]]
    assert len(nombres) >= 3 and all(x != y for x, y in zip(nombres, nombres[1:]))
    pedido = [p for p in r["pasos"] if p["pedido"]]
    assert len(pedido) == 1 and canciones[pedido[0]["b"]].genero == "y"
    assert 0 <= pedido[0]["pedido"]["espera_s"] <= CFG["dj"]["atender_s"] * 2.5


def test_un_pedido_que_no_se_puede_mezclar_no_se_pierde(detector):  # noqa: F811
    cfg = copy.deepcopy(CFG)
    cfg["dj"] |= {"minimo_s": 30, "maximo_s": 70, "resto_b_s": 60, "opciones": 1, "ritmo": None}
    canciones = [falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2), falsa("d", 97, (2, 4), 4)]
    for c, g in zip(canciones, "xxy"):
        c.genero = g
    dj = DJ.__new__(DJ)
    dj.cfg, dj.detector, dj.avisar, dj.bib = cfg, detector, lambda *_: None, BibliotecaFalsa(canciones)
    dj.azar, dj.historial, dj.tocadas, dj.rechazos = np.random.default_rng(1), [], [], 0
    original, primera = dj.buscar_paso, []

    def terco(a, fichas, *r, **k):
        """La primera canción nunca se deja mezclar con el pedido."""
        primera.append(a.id)
        return None if a.id == primera[0] and fichas[0]["g"] == "y" else original(a, fichas, *r, **k)

    dj.buscar_paso = terco
    r = dj.tocar("x", 2.5, [Pedido(10, "y")])
    assert [p["pedido"]["texto"] for p in r["pasos"] if p["pedido"]] == ["y"]


def test_las_uniones_no_dejan_huecos_ni_golpes(sesion):
    r, _ = sesion
    x = r["audio"]
    assert np.isfinite(x).all() and np.abs(x).max() <= CFG["motor"]["pico_maximo"] + 1e-6
    salto = np.abs(np.diff(x.mean(1)))
    normal = np.percentile(salto, 99.99)
    assert salto.max() < 3 * normal
    bloques = np.sqrt((x[: len(x) // FS * FS].reshape(-1, FS, 2) ** 2).mean((1, 2)))
    assert bloques[:-9].min() > 0.05 * np.median(bloques)


def test_el_beat_sigue_parejo_en_toda_la_sesion(sesion, detector):  # noqa: F811
    r, _ = sesion
    t = detector.analizar(r["audio"], FS).tiempos
    pasos = np.diff(t)
    medio = np.median(pasos)
    assert (np.abs(pasos - medio) < 0.08 * medio).mean() > 0.97


def test_el_gusto_sale_de_los_votos_con_prudencia(tmp_path):
    cfg = {"rutas": {"evaluacion": str(tmp_path)}}
    assert gusto.por_tecnica(cfg) == {}
    votos = [("s", f"{n}-eco-y-salida.wav", "buena") for n in range(12)] + [("s", f"{n}-corte.wav", "mala") for n in range(12)]
    votos += [("t", "1-corte.wav", "mala"), ("t", "1-corte.wav", "buena")]  # vale el último voto
    (tmp_path / "escuchas.jsonl").write_text(
        "\n".join(f'{{"sesion": "{s}", "archivo": "{a}", "nota": "{n}"}}' for s, a, n in votos), "utf-8")
    g = gusto.por_tecnica(cfg)
    assert 0.1 < g["corte"] < 0.5 < g["eco y salida"] < 0.9
    assert g["corte"] < g[""] < g["eco y salida"]
    # Lo que nunca se votó tiene un impulso aparte para que se pruebe: no se hace pasar por gusto
    assert gusto.curiosidad(cfg, "nueva") == 1 and gusto.curiosidad(cfg, "corte") == 0


def test_tipos_de_entrada_y_cuanto_suena():
    h = {"compases": np.arange(100), "frag_compas": np.arange(0, 100, 2), "hits": np.array([[24, 40, 0.9], [60, 76, 1.0]])}
    assert [ganchos.clase_entrada(h, k) for k in (4, 16, 24, 22, 32, 52, 60)] == ["inicio", "inicio", "hit", "antes", "antes", "antes", "hit"]
    mejor = lambda tipo: int(h["frag_compas"][ganchos.al_entrar(h, 0, tipo).argmax()])
    assert mejor("inicio") == 0 and mejor("antes") in (16, 52) and mejor("hit") == 60
    dj = DJ.__new__(DJ)
    dj.cfg = copy.deepcopy(CFG)
    a = SimpleNamespace(huella={"bpm": 96.0, "duracion": 260.0})
    for ritmo, plan in CFG["dj"]["ritmos"].items():
        dj.cfg["dj"]["ritmo"] = ritmo
        for tipo, (menos, mas) in plan["suena"].items():
            libre, (desde, hasta), tope = dj.ventana(Estado(a, 1.0, [], entro=10.0, tipo=tipo))
            assert desde == min(10 + menos, tope - 45) and hasta <= tope and hasta - desde <= mas - menos
    # Una canción que ya va por el final todavía tiene dónde buscar salida
    _, (desde, hasta), tope = dj.ventana(Estado(a, 1.0, [], entro=150.0, tipo="inicio"))
    assert hasta - desde >= 40 and hasta <= tope


def test_la_ola_se_repite_y_un_pedido_no_la_mueve():
    dj = DJ.__new__(DJ)
    dj.cfg = copy.deepcopy(CFG)
    ola = CFG["dj"]["ritmos"][CFG["dj"]["ritmo"]]["ola"]
    e = Estado(None, 1.0, [])
    vistos = []
    for e.turno in range(2 * len(ola)):
        vistos.append(list(dj.ola(e)))
    assert vistos == ola + ola and {x[0] for x in ola} == {"inicio", "antes", "hit"}


def test_la_ruta_aguanta_500_canciones():
    """Rápida, sin repetir canción ni artista seguido, y con tempos que se pueden unir."""
    import time
    from types import SimpleNamespace

    z = np.random.default_rng(0)
    fichas = [{"id": str(k), "ruta": f"x/{k:03d} - Artista {k % 90} - Tema {k}.mp3", "genero": "x",
               "bpm": float(z.choice([90, 100, 126, 180]) + z.normal(0, 4))} for k in range(500)]
    huella = lambda f: {"bpm": f["bpm"], "tono": np.array([int(z.integers(12)), 1]), "lufs": -12.0, "f_densidad": z.random(50)}
    listas = {(f["id"], "[]"): SimpleNamespace(id=f["id"], huella=huella(f)) for f in fichas}
    dj = dj_mod.DJ.__new__(dj_mod.DJ)
    dj.cfg, dj.tocadas, dj._ruta, dj.hacia = config.cargar(), ["0", "7"], (None, []), []
    dj.bib = SimpleNamespace(listas=listas, fichas=fichas)
    a = listas["0", "[]"]
    t = time.perf_counter()
    r = dj.planear(a, fichas, 0, 8)
    tardo = time.perf_counter() - t
    assert len(r) == 8 == len({f["id"] for f in r}) and not {"0", "7"} & {f["id"] for f in r}
    nombres = ["artista 0"] + [dj_mod.artista(f) for f in r]
    assert all(x != y for x, y in zip(nombres, nombres[1:]))
    bpm = [a.huella["bpm"]] + [f["bpm"] for f in r]
    salto = [min(abs(np.log2(x / y) + k) for k in (-1, 0, 1)) for x, y in zip(bpm, bpm[1:])]
    assert max(salto) < 0.08
    assert tardo < 2 and dj.planear(a, fichas, 0, 8) is r   # la segunda vez sale de la memoria


def test_un_pedido_que_no_cabe_elige_una_cancion_puente():
    """De 90 a 126 bpm no se puede ir de una: la siguiente tiene que acercarse a lo pedido, y luego se olvida."""
    from types import SimpleNamespace

    tono = np.array([0, 1])
    ficha = lambda k, bpm: {"id": k, "ruta": f"x/{k}.mp3", "genero": "x", "bpm": bpm}
    fichas = [ficha("igual", 90.0), ficha("medio", 97.0), ficha("lejos", 84.0)]
    pedida = ficha("pedida", 104.0)
    listas = {(f["id"], "[]"): SimpleNamespace(id=f["id"], huella={"bpm": f["bpm"], "tono": tono, "lufs": -12.0, "f_densidad": np.ones(9)})
              for f in (*fichas, pedida)}
    dj = dj_mod.DJ.__new__(dj_mod.DJ)
    dj.cfg, dj.tocadas, dj._ruta, dj.hacia = config.cargar(), [], (None, []), []
    dj.bib = SimpleNamespace(listas=listas, fichas=[*fichas, pedida])
    a = SimpleNamespace(id="a", huella={"bpm": 90.0, "tono": tono})
    primera = lambda: dj.opciones(a, fichas)[0]["id"]
    assert primera() == "igual"
    dj.buscar_paso = lambda *x, **y: None
    e = SimpleNamespace(a=a, g=1.0)
    assert dj.paso_pedido(e, [pedida], 0.0, 100.0) is None
    assert dj.hacia == [pedida] and primera() == "medio"
    dj.buscar_paso = lambda *x, **y: "paso"
    assert dj.paso_pedido(e, [pedida], 0.0, 100.0) == "paso" and dj.hacia == [] and primera() == "igual"


def test_de_una_cancion_sin_pulso_claro_se_sale_sin_juntar_los_ritmos(detector, monkeypatch):  # noqa: F811
    """Caso real: Llorarás. Con todas quedaba a medio beat, y la fiesta se quedaba pegada en ella."""
    cfg = copy.deepcopy(CFG)
    cfg["dj"] |= {"minimo_s": 30, "maximo_s": 70, "resto_b_s": 60, "opciones": 1, "ritmo": None}
    canciones = [falsa(n, bpm, s, k) for k, (n, bpm, s) in enumerate([("a", 96, (3,)), ("b", 100, (0, 2, 4, 6)), ("c", 98, (1, 5)), ("d", 97, (2, 4))], 1)]
    dj = DJ.__new__(DJ)
    dj.cfg, dj.detector, dj.avisar, dj.bib = cfg, detector, lambda *_: None, BibliotecaFalsa(canciones)
    dj.azar, dj.historial, dj.tocadas, dj.rechazos = np.random.default_rng(1), [], [], 0
    real = dj_mod.medir.medir
    monkeypatch.setattr(dj_mod.medir, "medir", lambda m, a, b, *r: real(m, a, b, *r) | ({"separacion_ms": 250.0} if a.id == "a" else {}))
    e = dj.empezar("a")
    libre, normal, tope = dj.ventana(e)
    paso = dj.paso_normal(e, normal, tope)
    assert dj.sin_pulso == {"a"} and dj.rechazos <= cfg["dj"]["pulso_dudoso"]["intentos"] + 3
    c = paso.candidata
    assert c.tecnica.nombre == "relevo de bases" and c.medidas["rescate"] == ["beats separados 250.0 ms"]
    trozo, g, sigue = dj.coser(e, paso)
    datos = dj.avanzar(e, paso, len(trozo), g, sigue, None)
    assert datos["rescate"] and "rescate" not in datos["medidas"]        # el reporte lo dice
    assert aprender.marca_reservada(cfg, datos) == {"rescate": True}     # y su voto no enseña
    # Un pedido con esa canción sonando también se atiende así, y las demás siguen exigiendo ritmo
    e.a = canciones[0]
    assert dj.paso_pedido(e, [f for f in dj.bib.fichas if f["id"] == "c"], normal[0], tope).candidata.medidas["rescate"]
    e = dj_mod.Estado(canciones[1], 1.0, dj.bib.fichas)
    otro = dj.paso_normal(e, *dj.ventana(e)[1:])
    assert "rescate" not in otro.candidata.medidas and dj.sin_pulso == {"a"} and otro.b.id != "a"


def test_un_pedido_que_no_combina_se_puede_poner_igual_y_se_recomienda_otra(detector, monkeypatch):  # noqa: F811
    cfg = copy.deepcopy(CFG)
    cfg["dj"] |= {"minimo_s": 30, "maximo_s": 70, "resto_b_s": 60, "opciones": 1, "ritmo": None}
    canciones = [falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2), falsa("c", 98, (1, 5), 3), falsa("d", 97, (2, 4), 4)]
    dj = DJ.__new__(DJ)
    dj.cfg, dj.detector, dj.avisar, dj.bib = cfg, detector, lambda *_: None, BibliotecaFalsa(canciones)
    dj.azar, dj.historial, dj.tocadas, dj.rechazos = np.random.default_rng(1), [], [], 0
    real = dj_mod.medir.medir
    monkeypatch.setattr(dj_mod.medir, "medir", lambda m, a, b, *r: real(m, a, b, *r) | ({"separacion_ms": 90.0} if b.id == "c" else {}))
    e = dj.empezar("a")
    libre, normal, tope = dj.ventana(e)
    pedida = [f for f in dj.bib.fichas if f["id"] == "c"]
    assert dj.paso_pedido(e, pedida, normal[0], tope) is None and dj.hacia == pedida     # por defecto se respeta el ritmo
    paso = dj.paso_pedido(e, pedida, normal[0], tope, igual=True, probado=True)
    assert paso.b.id == "c" and paso.candidata.tecnica.nombre == "relevo de bases" and paso.candidata.medidas["rescate"] and dj.hacia == []
    f = dj.recomendar(e, pedida, normal[0], tope)
    assert f["id"] in ("b", "d") and dj.hacia == []
    assert dj.recomendar(e, dj.bib.fichas, normal[0], tope) is None      # si pidieron de todo, no queda otra que recomendar


def test_el_salto_de_tempo_se_mide_como_se_baila():
    assert dj_mod.salto_tempo(98, 129) == pytest.approx(0.316, abs=0.001) and dj_mod.salto_tempo(129, 98) == pytest.approx(0.316, abs=0.001)
    assert dj_mod.salto_tempo(94, 188) == 0 and dj_mod.salto_tempo(97, 188) == pytest.approx(0.032, abs=0.001)      # el doble se baila igual
    assert dj_mod.salto_tempo(0, 100) == 0


def _en_vivo(detector, canciones):  # noqa: F811
    cfg = copy.deepcopy(CFG)
    cfg["dj"] |= {"minimo_s": 30, "maximo_s": 70, "resto_b_s": 60, "opciones": 2, "ritmo": None}
    dj = DJ.__new__(DJ)
    dj.cfg, dj.detector, dj.avisar, dj.bib = cfg, detector, lambda *_: None, BibliotecaFalsa(canciones)
    dj.azar, dj.historial, dj.tocadas, dj.rechazos = np.random.default_rng(1), [], [], 0
    return dj


def test_no_salta_a_otro_tempo_si_hay_una_cancion_cercana(detector):  # noqa: F811
    """Queja del 25 de diciembre: pasó de 98 a 129 BPM con un loop habiendo otras del mismo género a 98. De los votos, más de 8 % gustó 6 de 23 veces."""
    canciones = [falsa("a", 96, (3,), 1), falsa("lejos", 124, (0, 2, 4, 6), 2), falsa("cerca", 98, (1, 5), 3)]
    for s in range(3):
        dj = _en_vivo(detector, canciones)
        dj.azar = np.random.default_rng(s)
        e = dj.empezar("a")
        libre, normal, tope = dj.ventana(e)
        for paso in (dj.paso_normal(e, normal, tope), dj.paso_pedido(e, dj.bib.fichas[1:], libre, tope)):
            assert paso.b.id == "cerca" and dj_mod.salto_tempo(96, float(paso.b.huella["bpm"])) < 0.08


def test_prefiere_fundir_y_que_el_volumen_no_salte():
    dj = DJ.__new__(DJ)
    dj.cfg = copy.deepcopy(CFG)
    x = lambda bpm: SimpleNamespace(huella={"f_bpm": np.array([bpm])})
    c = lambda nombre: SimpleNamespace(tecnica=next(t for t in tecnicas.todas() if t.nombre == nombre), i=0, j=0)
    vale = lambda nombre, de, a: dj.comodidad(x(de), x(a), c(nombre))
    assert vale("fusión por pistas", 96, 98) == vale("fusión con la voz de A", 96, 98) > vale("loop que se acorta", 96, 98) == 0
    loop = [vale("loop que se acorta", 98, bpm) for bpm in (101, 107, 113.7, 129)]
    assert loop[0] == 0 and loop == sorted(loop, reverse=True)
    assert loop[2:] == pytest.approx([-CFG["dj"]["castigo_tempo"], -2 * CFG["dj"]["castigo_tempo"]], abs=0.01)     # 16 % y 32 %
