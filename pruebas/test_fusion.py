"""Fusión por pistas: lo que pidió el usuario el 24 de diciembre. Nadie corta a nadie, los instrumentos se relevan y el tempo camina."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import FS, cancion_sintetica
from test_motor import CFG, cumple, detector, falsa  # noqa: F401

from dj_auto import tecnicas
from dj_auto.motor import aprender, medir, mezclar
from dj_auto.tecnicas import base, fusion


@pytest.fixture(scope="module")
def pareja():
    a, b = falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2)
    b.huella["tono"] = a.huella["tono"]      # en estas dos las notas se llevan bien
    return a, b


def candidata(a, b, nombre, largo=None):
    cs, _, m = mezclar.generar(a, b, CFG)
    return next(c for c in cs if c.tecnica.nombre == nombre and largo in (None, c.largo)), m


def test_el_corte_ya_no_existe():
    assert not {t.nombre for t in tecnicas.todas()} & {"corte en el uno", "puente con eco"}


@pytest.mark.parametrize("razon", [1.02, 0.97, 1.09, 0.9, 1.14])
def test_el_tempo_camina_sin_estirar_de_mas(razon):
    """Mientras se oye, ninguna canción se aleja de su tempo más de lo que manda la regla."""
    tope, puente = CFG["reglas"]["tempo_max"], 12
    for entra, sale in ((2, 10), (4, 8), (6, 12), (2, 4)):
        ruta = fusion.camino(razon, puente, entra, sale, tope)
        assert ruta is not None and ruta[0] == 0 and (np.diff(ruta) >= 0).all()
        assert ruta[-1] == 1 or sale == puente      # si A suena hasta el final, el resto lo camina B sola
        de_a, de_b = np.abs(razon ** ruta[: sale + 1] - 1), np.abs(razon ** (ruta[entra:] - 1) - 1)
        assert max(de_a.max(), de_b.max()) <= tope


@pytest.mark.parametrize("razon", [1.09, 0.88, 1.14])
def test_el_tempo_nunca_da_un_salto(razon):
    """Ni dentro del puente ni cuando B queda al frente."""
    ta, tb = np.arange(300) * 0.6 * FS, np.arange(300) * 0.6 * razon * FS
    for entra, sale in ((2, 12), (4, 12), (4, 8)):
        ruta = fusion.camino(razon, 12, entra, sale, CFG["reglas"]["tempo_max"])
        rejilla, final = fusion.hacer_rejilla(ta, tb, 100, 100, 12, ruta, 48, 0.0)
        pasos = np.diff(np.r_[rejilla, final[1:]])
        assert np.abs(np.diff(np.log(pasos))).max() < 0.012 and pasos[-1] == pytest.approx(0.6 * razon * FS)


def test_dos_canciones_muy_lejanas_no_se_fuerzan():
    assert fusion.camino(1.25, 12, 2, 10, CFG["reglas"]["tempo_max"]) is None


def test_la_pista_aparte_no_hace_clic_ni_mueve_los_golpes():
    x, tiempos = cancion_sintetica([0.6] * 64)
    c = SimpleNamespace(huella={"tiempos": tiempos}, capas=np.stack([np.stack([x, x], 1) if x.ndim == 1 else x] * 4).astype(np.float32))
    beats = tiempos * FS
    y, marcas = fusion.secuencia(c, [0], [8, 12, 16], beats)
    ini = int(round(beats[8]))
    assert np.array_equal(y[0, int(marcas[0]): int(marcas[0]) + 5 * FS], c.capas[0, ini: ini + 5 * FS, 0])   # lo seguido queda igual
    y, marcas = fusion.secuencia(c, [0], [8, 12, 8, 12, 999], beats)
    assert np.allclose(np.diff(marcas), 0.6 * FS, atol=1)
    normal = np.abs(np.diff(c.capas[0, :, 0])).max()
    union = int(marcas[8])
    assert np.abs(np.diff(y[0, union - 600: union + 600])).max() <= 1.05 * normal
    assert np.abs(y[0, int(marcas[17]): int(marcas[19])]).max() == 0   # fuera de la canción hay silencio, no un error


@pytest.mark.parametrize("nombre", ["fusión por pistas", "fusión con la voz de A"])
def test_los_instrumentos_se_relevan_y_nadie_corta_a_nadie(pareja, nombre):
    a, b = pareja
    c, m = candidata(a, b, nombre)
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    marcas = np.linspace(r.inicio, r.entrada, c.largo // 4 + 1).astype(int)
    fuerza = lambda x: np.array([float((x[:, p:q] ** 2).sum()) for p, q in zip(marcas, marcas[1:])])
    ea, eb = fuerza(r.a), fuerza(r.b)
    parte = ea / (ea + eb)
    juntas = np.minimum(parte, 1 - parte) > 0.02
    assert juntas.sum() >= 3                                        # conviven varios compases
    golpes = np.array([np.abs(r.a[0, p:q] + r.b[0, p:q]).max() for p, q in zip(marcas, marcas[1:])])
    assert golpes.min() > 0.3 * golpes.max()                        # la batería nunca se cae
    assert r.receta["plan"]["entra"] >= 2 and "Plan de" in r.notas[0]   # primero respira la base de A


def test_la_voz_de_a_sobre_b_cumple_las_reglas(pareja, detector):  # noqa: F811
    a, b = pareja
    for largo in (32, 48):
        c, m = candidata(a, b, "fusión con la voz de A", largo)
        r = cumple(a, b, c, m, detector)
        puente = slice(r.inicio, r.entrada)
        assert np.abs(r.a[3, puente]).max() > 0 and np.abs(r.b[:3, puente]).max() > 0


def test_el_relevo_de_bases_no_estira_ni_junta_ritmos():
    a, b = falsa("a", 96, (3,), 1), falsa("c", 122, (0, 2, 4, 6), 2)
    c, m = candidata(a, b, "relevo de bases")
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    borde = int(0.02 * FS)
    assert r.estirado < 0.002 and r.juntas is None
    assert np.abs(r.b[:2, : r.ritmo_en - borde]).max() == 0 and np.abs(r.a[:2, r.ritmo_en + borde:]).max() == 0
    cruce = slice(r.ritmo_en - int(2 * r.beat), r.ritmo_en + int(2 * r.beat))
    assert np.abs(r.a[2, cruce]).max() > 0 and np.abs(r.b[2, cruce]).max() > 0      # las melodías sí se cruzan


def test_si_b_queda_corrida_se_corrige_sola(pareja, detector):  # noqa: F811
    """El análisis de B dice que sus golpes van 30 ms tarde. Antes esa mezcla se botaba."""
    a, b = pareja
    c, m = candidata(a, b, "fusión por pistas", 32)
    bien = b.huella["tiempos"]
    try:
        b.huella["tiempos"] = bien + 0.03
        r = mezclar.ensayar(c, a, b, m, detector, CFG)
    finally:
        b.huella["tiempos"] = bien
    assert not c.rotas and c.medidas["separacion_ms"] <= CFG["reglas"]["separacion_ms"]
    assert c.medidas["corregida"]["antes_ms"] > CFG["reglas"]["separacion_ms"]
    assert abs(c.medidas["corregida"]["movida_ms"]) == pytest.approx(30, abs=8) or c.medidas["corregida"]["golpe_a_golpe"]
    assert r.receta["plan"]


def test_no_corrige_si_las_dos_cuentas_no_coinciden():
    reglas = CFG["reglas"]
    med = lambda ms, golpes, dispersion=5.0: {"separacion_ms": 90.0, "desfase": {"ms": ms, "golpes_ms": golpes, "dispersion_ms": dispersion}}
    rota = ["beats separados 90.0 ms"]
    assert medir.correccion(med(80.0, 78.0), rota, reglas, {})["correr"] == pytest.approx(-0.08 * FS)
    assert medir.correccion(med(80.0, 10.0), rota, reglas, {}) == {}                 # una sola cuenta no basta
    assert medir.correccion(med(80.0, 78.0, 40.0), rota, reglas, {}) == {}           # y si baila, moverla no sirve
    assert medir.correccion(med(80.0, 78.0), [*rota, "saturación"], reglas, {}) == {}


def _callada(puente):
    """A ya no canta y B canta desde donde la dejen."""
    return {"cierres": np.zeros(1), "canta_a": np.zeros((1, puente)), "mudo": np.zeros((1, puente + 1)), "aire": np.zeros(1),
            "canta_b": np.array([[np.arange(puente) >= v for v in range(puente + 1)]], float)}


def _datos(puente=12, turnos=None):
    plano = np.full(puente, 0.02)
    return {"puente": puente, "sobre": False, "armonia": 0.8, **{k: plano for k in ("golpe_a", "golpe_b", "golpe_a_vuelta", "golpe_b_vuelta")},
            **{k: plano / 3 for k in ("bajo_a", "bajo_b", "melodia_a", "melodia_b", "voz_a", "voz_b")}, "armonia_voz": 0.8, "turnos": turnos or _callada(puente),
            "antes": -14.0, "despues": -14.0, "meta": np.full(puente, -14.0)}


def test_los_planes_nuevos_se_parecen_a_los_que_gustaron():
    bueno = dict(base=8, percusion=4, bajo=8, sale=6, baja=4, entra=2, sube=4, voz=10, vuelta_a=1, vuelta_b=0, compases=12)
    def cerca(padres):
        planes = [fusion.inventar(_datos(), 1.03, 0.08, np.random.default_rng(s), padres, [])[0] for s in range(12)]
        parecido = [1 - np.abs(fusion.vector(p, 12) - fusion.vector(bueno, 12)).mean() for p in planes]
        return np.mean(parecido), len({tuple(p.values()) for p in planes})
    (sin, _), (con, distintos) = cerca([]), cerca([bueno])
    assert con > sin + 0.05 and distintos >= 6      # aprende de lo que gustó sin copiarlo siempre


def _voces(tiempos, frases):
    """Una canción de mentira a 120 BPM que solo canta en esas frases (en beats)."""
    canta = np.array([any(p <= x < q for p, q in frases) for x in range(tiempos)], float)
    return {"tiempos": np.arange(tiempos) * 0.5, "frases": np.array(frases, float).reshape(-1, 2) * 0.5, "voz_beat": canta, "bpm": 120.0}


def test_a_solo_calla_al_final_de_una_frase():
    h = _voces(200, [(90, 98), (104, 110), (112, 126), (128, 160)])
    assert fusion.cierres_de(h, 100, 47) == pytest.approx([0, 10, 26])       # ya había callado: puede no volver a cantar
    assert fusion.cierres_de(h, 94, 47) == pytest.approx([4, 16, 32])        # está cantando: termina esa frase
    assert fusion.cierres_de(_voces(200, []), 100, 47) == pytest.approx([0])


def test_en_el_relevo_de_bases_a_no_calla_en_una_pausa_corta_de_la_linea():
    # Queja al escuchar: la voz se corta antes de terminar la frase. Pausas de 1 beat: la línea sigue
    h = _voces(200, [(90, 98), (99, 110), (111, 126), (132, 160)])
    assert fusion.cierres_de(h, 94, 47) == pytest.approx([4, 16, 32])               # cada pausa sirve cuando B canta enseguida
    assert fusion.cierres_de(h, 94, 47, oidas=True) == pytest.approx([32])          # en el relevo, solo donde la línea termina


def test_no_calla_a_quien_canta_para_dejar_un_hueco_largo():
    # Queja del usuario: A callaba muy pronto y quedaba un rato largo sin voz
    a, b = _voces(300, [(60, 99.5), (100, 115), (116, 131), (132, 170)]), _voces(300, [(84, 95), (100, 140)])
    cierres = fusion.cierres_de(a, 100, 47)
    voces = fusion.turnos(a, b, 100, 100, 12, cierres)
    assert voces["mudo"][0].min() >= 15 and voces["mudo"].min() <= 4         # callar de una deja 16 s; terminar la frase, casi nada
    for s in range(12):
        plan = fusion.inventar(_datos(12, voces), 1.03, 0.08, np.random.default_rng(s), [], [])[0]
        assert voces["mudo"][int(fusion.callar(plan["calla"], cierres, 48)[0]), plan["voz"]] <= fusion.MUDO_S
        assert min(abs(cierres / 4 - plan["calla"])) < 0.01


def test_la_voz_de_a_no_queda_sobre_el_bajo_de_b_si_no_se_llevan():
    a, b = _voces(300, [(60, 99.5), (100, 115), (116, 131), (132, 143)]), _voces(300, [(100, 140)])
    d = _datos(12, fusion.turnos(a, b, 100, 100, 12, fusion.cierres_de(a, 100, 47))) | {"armonia_voz": 0.3}
    for s in range(12):
        plan = fusion.inventar(d, 1.03, 0.08, np.random.default_rng(s), [], [])[0]
        assert plan["calla"] <= plan["bajo"]


def test_se_prefieren_uniones_donde_alguien_canta_pronto():
    h = lambda frases, *frag: _voces(400, frases) | {"frag": np.array(frag)}
    a, b = h([(60, 99), (100, 130), (132, 300)], 100), h([(150, 160), (164, 200), (300, 340)], 170, 250)
    s = fusion.sin_cantante(a, b, 48, 0.7)
    assert s[0] == pytest.approx([6, 34])        # 12 beats entre la frase de A y la de B, contra 68


def test_los_planes_votados_se_recuerdan_por_tipo(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    plan = dict(base=8, percusion=4, bajo=8, sale=6, baja=4, entra=2, sube=4, voz=10, vuelta_a=1, vuelta_b=0, compases=12)
    for n, (sobre, buena) in enumerate([(False, True), (False, False), (True, True)], 1):
        paso = {"a": "x", "b": "y", "tecnica": "fusión por pistas", "beats": 48, "factores": {}, "medidas": {
            "separacion_ms": 5.0, "salto_db": 0.0, "voces_juntas_beats": 0.0, "receta": {"plan": plan, "sobre": sobre, "filtro": "sube", "remate": "ninguno", "eco": "no"}}}
        aprender.votar_en_vivo(cfg, "s", n, paso, buena)
    buenos, malos = aprender.planes(cfg, False)
    assert len(buenos) == len(malos) == 1 and buenos[0]["base"] == 8 and buenos[0]["filtro"] == "sube"
    assert [len(x) for x in aprender.planes(cfg, True)] == [1, 0]
    assert aprender.familia(cfg) == ([], [])          # no se mezclan con las recetas de la inventada
    json.dumps(buenos)


def test_seguir_la_bateria_golpe_a_golpe(pareja):
    cfg = CFG | {"motor": CFG["motor"] | {"pegado": True}}
    a, _ = pareja
    a.__dict__.pop("_pegados", None)
    d = (fusion.golpes(a, cfg) - base.muestras_beats(a.huella))[8:-8] / FS * 1000
    assert np.abs(d - np.median(d)).max() < 8


def test_la_voz_de_b_no_abre_a_mitad_de_una_frase(tmp_path):
    """Con los acordes de B en vuelta su voz se abría 2 beats antes de entrar, cantara lo que cantara: se oía la cola de una palabra."""
    cfg = CFG | {"rutas": CFG["rutas"] | {"evaluacion": str(tmp_path)}}      # sin votos: así empieza quien no tiene nada entrenado
    a, b = falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2)
    cs, _, m = mezclar.generar(a, b, cfg)
    # B entra tan cerca de su principio que no tiene compases propios para todo el puente: sus acordes van en vuelta
    vistas = 0
    for c in [c for c in cs if c.tecnica.nombre == "fusión por pistas" and 16 <= b.huella["frag"][c.j] < c.largo][:2]:
        r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, cfg)
        suena = np.flatnonzero(np.abs(r.b[base.VOZ, : r.entrada]).max(1) > 0.005)
        vistas += 1
        if len(suena) and r.entrada - suena[0] > 0.2 * r.beat:
            antes = r.colocada.cruda[base.VOZ, max(0, suena[0] - int(0.15 * FS)): max(1, suena[0] - int(0.05 * FS))]
            assert np.abs(antes).max() < 0.005, (c.i, c.j, c.largo)
    assert vistas


def test_despues_del_relevo_b_suena_a_su_propio_tempo():
    """Queja del 25 de diciembre: en el relevo de bases la voz que entraba sonaba deformada. B quedaba sola al tempo de A y tardaba 32 beats en volver al suyo."""
    a, b = falsa("a", 96, (3,), 1), falsa("c", 122, (0, 2, 4, 6), 2)
    c, m = candidata(a, b, "relevo de bases")
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    e = r.colocada
    pasos = np.diff(e.destino)[-CFG["motor"]["despues_beats"]:] / np.diff(e.origen)[-CFG["motor"]["despues_beats"]:]
    assert np.abs(pasos - 1).max() < 0.002
    # Y en el sonido: 1, 5 y 9 s después, los golpes siguen donde estarían en la grabación de B
    golpe = lambda x: np.convolve(np.abs(x), np.ones(220) / 220, "same")
    suena, propia, kb = golpe(r.b_golpes[:, 0]), golpe(b.capas[0, :, 0]), int(round(base.muestras_beats(b.huella)[int(b.huella["frag"][c.j])]))
    for s in (1, 5, 9):
        p, q, n, tope = r.entrada + s * FS, kb + s * FS, 2 * FS, int(0.15 * FS)
        parecido = [float(np.corrcoef(suena[p: p + n: 20], propia[q + d: q + d + n: 20])[0, 1]) for d in range(-tope, tope + 1, 40)]
        corrido = abs(int(np.argmax(parecido)) * 40 - tope) / FS
        assert max(parecido) > 0.9 and corrido < 0.012, (s, max(parecido), corrido)


def test_el_bajo_de_a_suelta_antes_de_que_entre_el_de_b(monkeypatch):
    """Lo hacen los DJs en 6 de cada 10 cambios, y también las mezclas votadas buenas. El resto de los instrumentos sigue sonando.

    Si debajo del bajo no queda nada, no suelta: sería un hueco.
    """
    a, b = falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2)
    b.huella["tono"] = a.huella["tono"]
    c, m = candidata(a, b, "fusión por pistas", 48)
    sortear = aprender.sortear

    def con(aire):
        monkeypatch.setattr(aprender, "sortear", lambda op, clave, *x: aire if clave == "aire" else sortear(op, clave, *x))
        return c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)

    solo = con("compas")          # en estas dos no hay acordes: entre golpe y golpe solo está el bajo
    assert solo.receta["aire"] == "no" and not any("suelta" in n for n in solo.notas)
    for z in (a, b):              # con acordes debajo, sí
        s = np.arange(z.capas.shape[1]) / FS
        z.capas[base.MELODIA] += (0.08 * sum(np.sin(2 * np.pi * f * s) for f in (220, 277.2, 329.6)))[:, None].astype(np.float32)
    r = {k: con(k) for k in ("no", "compas")}
    x, plan = r["compas"], r["compas"].receta["plan"]
    assert x.receta["aire"] == "compas" and plan == r["no"].receta["plan"]
    fuerza = lambda y, k, p, q: float(np.sqrt((y[k, p:q] ** 2).mean()))
    entra = min(x.uniones, key=lambda u: abs(u - (x.inicio + plan["bajo"] / plan["compases"] * (x.entrada - x.inicio))))
    p, q = int(entra - 3.5 * x.beat), int(entra - 0.5 * x.beat)
    bajo = lambda z: fuerza(z.a, base.BAJO, p, q) + fuerza(z.b, base.BAJO, p, q)
    assert bajo(x) < 0.05 * bajo(r["no"]) and fuerza(x.b, base.BAJO, int(entra + 0.5 * x.beat), int(entra + 3 * x.beat)) > 0.01
    assert fuerza(x.a + x.b, base.BATERIA, p, q) > 0.5 * fuerza(r["no"].a + r["no"].b, base.BATERIA, p, q)
