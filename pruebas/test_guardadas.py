"""Géneros que no combinan, mezclas muy buenas, mezclas guardadas y la pantalla de entrenar."""

import copy
import json
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import FS
from test_dj import BibliotecaFalsa
from test_motor import CFG, detector, falsa  # noqa: F401
from test_servicio import canciones, empezar, servicio  # noqa: F401
from test_vivo import esperar

from dj_auto import diario
from dj_auto.motor import aprender, estilos, guardadas, gusto
from dj_auto.motor.dj import DJ, Estado, Paso
from dj_auto.motor.practica import Practica
from dj_auto.motor.salida import Aparte, Muda, Salida


MEDIDAS = {"separacion_ms": 3.0, "salto_db": 0.0, "voces_juntas_beats": 0.0, "receta": {}}


# Géneros

def votar(cfg, lista):
    """`lista`: (géneros, nota, técnica) de cada voto."""
    for n, (g, nota, tecnica) in enumerate(lista, 1):
        paso = {"a": f"a{n}", "b": f"b{n}", "ids": [f"a{n}", f"b{n}"], "generos": list(g), "tecnica": tecnica, "beats": 32, "factores": {}, "medidas": MEDIDAS}
        aprender.votar_en_vivo(cfg, "vivo-1", n, paso, nota != "mala", muy=nota == "muy buena")


@pytest.fixture
def ev(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    return cfg


def test_dos_generos_que_nunca_gustan_se_evitan_y_no_culpan_a_la_tecnica(ev):
    igual, mal = ("Salsa", "Salsa"), ("Reggaetón", "Salsa")
    votar(ev, [(igual, "buena", "eco y salida")] * 6 + [(igual, "mala", "eco y salida")] * 3 + [(mal, "mala", "cambio de bajo")] * 5 + [(("Cumbia", "Salsa"), "mala", "eco y salida")])
    assert estilos.choca(ev, "salsa", "REGGAETON") == (0, 5) and estilos.castigo(ev, *mal) > 0.5
    assert estilos.choca(ev, "Cumbia", "Salsa") is None                 # un solo voto no alcanza
    assert estilos.castigo(ev, "Salsa", "Salsa") == 0 and estilos.castigo(ev, "", "Salsa") == 0
    assert estilos.castigo(ev, "Cumbia", "Salsa") < estilos.castigo(ev, *mal)
    assert estilos.malas(ev) == [{"a": "Reggaetón", "b": "Salsa", "buenas": 0, "total": 5}]
    g = gusto.por_tecnica(ev)
    assert "cambio de bajo" not in g and g["eco y salida"] > 0.5         # sus cinco malas fueron de la pareja


def test_una_muy_buena_pesa_mas_y_deja_dos_padres(ev):
    votar(ev, [(("x", "x"), "buena", "uno"), (("x", "x"), "mala", "uno"), (("x", "x"), "muy buena", "dos"), (("x", "x"), "mala", "dos")])
    g = gusto.por_tecnica(ev)
    assert g["dos"] > g["uno"] and gusto.votos(ev)["dos"] == [True, False]
    x = aprender.recordar(ev)
    assert [(y["buena"], y["muy"]) for y in x] == [(True, False), (False, False), (True, True), (False, False)]
    buenos, malos = aprender._separar(ev, x, lambda y: y["archivo"])
    assert buenos == ["1-uno.wav", "3-dos.wav", "3-dos.wav"] and malos == ["2-uno.wav", "4-dos.wav"]


def test_los_votos_viejos_reciben_sus_generos_sin_perder_nada(ev):
    """Los reportes de antes no decían el género: se busca en la biblioteca y lo ya aprendido no cambia."""
    from dj_auto import config
    from dj_auto.ficha import Biblioteca

    carpeta = config.carpeta(ev, "evaluacion")
    diario.anotar(carpeta / "aprendizaje.jsonl", {"sesion": "s", "archivo": "1-x.wav", "mezcla": {"tecnica": "x", "beats": 32, "receta": {}, "opaco_s": 7}})
    diario.anotar(carpeta / "escuchas.jsonl", {"sesion": "s", "archivo": "1-x.wav", "nota": "buena"})
    destino = config.carpeta(ev, "salidas") / "mezclas" / "s"
    destino.mkdir(parents=True)
    (destino / "reporte.json").write_text(json.dumps({"a": "uno", "b": "dos", "mezclas": [{"archivo": "1-x.wav", "tecnica": "x", "beats": 32, "factores": {}, "medidas": MEDIDAS}]}), "utf-8")
    fichas = [{"id": "1", "ruta": "Salsa/uno.mp3"}, {"id": "2", "ruta": "Cumbia/dos.mp3"}]
    con = pytest.MonkeyPatch()
    con.setattr(Biblioteca, "todas", lambda self: fichas)
    try:
        x = aprender.recordar(ev)[0]
    finally:
        con.undo()
    assert x["generos"] == ["Salsa", "Cumbia"] and x["opaco_s"] == 7
    lineas = diario.leer(carpeta / "aprendizaje.jsonl")
    assert len(lineas) == 2 and "generos" not in lineas[0]["mezcla"]      # solo se agregan líneas


# Guardadas

def cancion(n, g="x"):
    azar = np.random.default_rng(ord(n))
    h = {"tiempos": np.arange(1, 390) * 0.5, "unos": np.arange(389) % 4 == 0, "bpm": 120.0, "duracion": 200.0, "lufs": -14.0, "frag": np.arange(0, 380, 8),
         "f_densidad": np.ones(48), "tono": np.array([0, 1])}
    return SimpleNamespace(id=n * 20, nombre=f"Tema {n}", genero=g, huella=h, capas=azar.uniform(-0.1, 0.1, (4, 200 * FS, 2)).astype(np.float32))


def paso_de(a, b, g=1.0):
    c = SimpleNamespace(tecnica=SimpleNamespace(nombre="eco y salida"), i=20, j=5, largo=16, puntaje=1.2, factores={"hit": np.float64(0.5)}, tipo="hit",
                        medidas={"inicio": FS, "entrada": 3 * FS, "fin": 5 * FS, "separacion_ms": 3.0, "receta": {"base": "a"}})
    audio = np.random.default_rng(2).uniform(-1.3, 1.3, (7 * FS, 2)).astype(np.float32)
    return Paso(b, c, audio * np.float32(g), 70 * FS, 6 * FS, 26 * FS, 0.0)


def test_una_guardada_vuelve_igual_a_otro_volumen(ev):
    a, b = cancion("a"), cancion("b")
    p = paso_de(a, b, 0.5)
    x = guardadas.guardar(ev, a, p, 0.5)
    assert guardadas.guardar(ev, a, p, 0.5) == x and len(guardadas.leer(ev)) == 1     # guardar dos veces no la repite
    q = guardadas.armar(ev, x, a, b, 0.8)
    assert (q.origen, q.union, q.sigue) == (p.origen, p.union, p.sigue) and (q.candidata.i, q.candidata.j) == (20, 5)
    assert np.abs(q.audio / 0.8 - p.audio / 0.5).max() < 1e-5                         # pasaba de 1 y tampoco se recortó
    assert q.candidata.medidas["entrada"] == 3 * FS and q.candidata.medidas["guardada"] == x["clave"]
    assert guardadas.juntas(ev) == {(a.id, b.id)}
    assert guardadas.quitar(ev, x["clave"]) and guardadas.leer(ev) == [] and not list(guardadas.donde(ev).glob("*.flac"))
    assert not guardadas.quitar(ev, x["clave"])


def dj_simple(cfg, canciones_):
    dj = DJ.__new__(DJ)
    dj.cfg, dj.avisar, dj.historial, dj.tocadas, dj.hacia, dj._ruta = cfg, lambda *_: None, [], [canciones_[0].id], [], (None, [])
    dj.bib, dj.azar = BibliotecaFalsa(canciones_), np.random.default_rng(1)
    return dj


def test_el_dj_repite_la_guardada_solo_si_todavia_alcanza(ev, monkeypatch):
    cfg = copy.deepcopy(CFG)
    cfg["rutas"] = ev["rutas"]
    a, b, c = cancion("a"), cancion("b"), cancion("c")
    guardadas.guardar(cfg, a, paso_de(a, b), 1.0)
    dj = dj_simple(cfg, [a, b, c])
    monkeypatch.setattr(dj, "buscar_paso", lambda *x, **y: "otra")
    e = Estado(a, 0.7, dj.bib.fichas)
    sale = guardadas.leer(cfg)[0]["sale_s"]
    paso = dj.paso_normal(e, (sale - 20, sale + 20), 180.0)
    assert paso.b is b and paso.candidata.medidas["guardada"] and np.abs(paso.audio).max() == pytest.approx(1.3 * 0.7, abs=0.01)
    e.cursor = int((sale - 1) * FS)                                  # la canción ya casi pasó ese punto
    assert dj.paso_normal(e, (sale + 5, sale + 40), 180.0) == "otra"
    e.cursor = 0
    dj.tocadas = [b.id]                                              # B acaba de sonar
    assert dj.paso_normal(e, (sale - 20, sale + 20), 180.0) == "otra"
    dj.tocadas, dj.alcanza = [a.id], lambda origen: False            # no da tiempo de prepararla
    assert dj.paso_normal(e, (sale - 20, sale + 20), 180.0) == "otra"


def test_las_guardadas_se_juntan_mas_y_los_generos_que_no_combinan_menos(ev):
    cfg = copy.deepcopy(CFG)
    cfg["rutas"] = ev["rutas"]
    a, b, c = cancion("a", "Salsa"), cancion("b", "Salsa"), cancion("c", "Reggaetón")
    dj = dj_simple(cfg, [a, b, c])
    for f, g in zip(dj.bib.fichas, ("Salsa", "Salsa", "Reggaetón")):
        f |= {"ruta": f"{g}/{f['id']}.mp3"}
    nota = lambda f: {x["id"]: n for n, x in enumerate(dj.opciones(a, dj.bib.fichas))}[f.id]
    votar(cfg, [(("Salsa", "Salsa"), "buena", "t")] * 5 + [(("Salsa", "Reggaetón"), "mala", "t")] * 6)
    assert nota(b) < nota(c) and dj.planear(a, dj.bib.fichas, 0, 1)[0]["id"] == b.id
    guardadas.guardar(cfg, a, paso_de(a, c), 1.0)
    dj._ruta = (None, [])
    assert nota(c) < nota(b) and dj.planear(a, dj.bib.fichas, 0, 1)[0]["id"] == c.id      # lo que la persona guardó manda


def test_en_la_fiesta_no_se_experimenta():
    from dj_auto.motor.dj import _con

    c = _con(CFG, SimpleNamespace(huella={"duracion": 200.0}), 10, 50)
    assert c["motor"]["experimentar"] == 0 == c["motor"]["pesos"]["curiosidad"] and CFG["motor"]["experimentar"] > 0


def test_guardar_desde_la_ventana(servicio):  # noqa: F811
    empezar(servicio)
    servicio.orden("siguiente")
    assert esperar(lambda: servicio.ultimo().get("votar"), 30)
    servicio.orden("votar", numero=1, buena=True, muy=True)
    servicio.orden("guardar", numero=1)
    assert esperar(lambda: servicio.busca(evento="guardadas"), 10)
    lista = servicio.busca(evento="guardadas")[-1]["lista"]
    assert len(lista) == 1 and servicio.busca(evento="aviso", codigo="guardada")
    servicio.orden("guardar", numero=1)
    assert esperar(lambda: servicio.busca(evento="aviso", codigo="ya_guardada"), 10)
    assert diario.leer(guardadas.donde(servicio.cfg).parent / "escuchas.jsonl")[-1]["nota"] == "muy buena"
    servicio.orden("olvidar", clave=lista[0]["clave"])
    assert servicio.busca(evento="guardadas")[-1]["lista"] == []


# La reserva se puede tirar

def test_vaciar_tira_la_reserva_sin_golpe_y_lo_nuevo_entra_enseguida():
    s = Salida({"latencia_s": 5})
    seno = lambda f, n: np.repeat(0.5 * np.sin(2 * np.pi * f * np.arange(n) / FS)[:, None], 2, 1).astype(np.float32)
    s.escribir(seno(100, 3 * FS))
    antes = s.sacar(FS)
    s.vaciar()
    s.escribir(seno(300, FS) * np.minimum(1, np.arange(FS) / 2000)[:, None].astype(np.float32))
    y = np.concatenate([antes, s.sacar(FS)])
    assert np.abs(np.diff(y[:, 0], 2)).max() < 3 * np.abs(np.diff(seno(300, FS)[:, 0], 2)).max()
    assert s.cortes == 0 and s.hay < FS * 0.2                        # de los 2 s que faltaban quedó un instante


def test_vaciar_el_sonido_de_otro_proceso():
    s = Aparte({"latencia_s": 4.0}, muda=True)
    for _ in range(35):
        s.escribir(np.zeros((FS // 10, 2), np.float32))
    assert s.atraso() > 2
    s.vaciar()
    assert esperar(lambda: s.atraso() < 1.2, 3)
    s.apagar(0)
    s.cerrar()


# Entrenar

def union(n, segundos=6.0):
    a, b = SimpleNamespace(id=f"a{n}", nombre=f"01 - G - Uno {n}", genero="x"), SimpleNamespace(id=f"b{n}", nombre=f"02 - G - Dos {n}", genero="y")
    dato = {"a": a.nombre, "b": b.nombre, "ids": [a.id, b.id], "generos": ["x", "y"], "tecnica": "inventada", "beats": 32, "factores": {},
            "medidas": MEDIDAS | {"inicio_s": 1.0, "entrada_s": 2.5, "fin_s": 3.0}}
    return SimpleNamespace(a=a, b=b, paso=None, audio=np.full((int(segundos * FS), 2), 0.01 * n, np.float32), desde=0, dato=dato)


@pytest.fixture
def practica(ev):
    hechas, sucesos = [], []

    def arma(cuantas=50, velocidad=4, **k):
        def uniones(seguir):
            for n in range(1, cuantas + 1):
                if not seguir():
                    return
                hechas.append(n)
                yield union(n, **k)

        p = Practica(ev, uniones, Muda({"latencia_s": 1.0}, velocidad=velocidad), lambda *_: None, lambda tipo, **d: sucesos.append((tipo, d)))
        p.hechas, p.sucesos = hechas, sucesos
        p.arrancar()
        todas.append(p)
        return p

    todas = []
    yield arma
    for p in todas:
        p.salir(0)
        p.toca.join(5), p.calcula.join(5)
        assert not p.toca.is_alive() and not p.calcula.is_alive()


def test_entrenar_toca_pregunta_y_el_voto_pasa_a_la_siguiente(practica, ev):
    p = practica()
    vistos = []
    assert esperar(lambda: vistos.append(p.estado()) or vistos[-1]["votar"], 10)
    assert any(v["proxima"] for v in vistos) and any(v["mezcla"] for v in vistos)       # se ve venir, mezclarse y preguntar
    assert not any(v["votar"] for v in vistos if v["mezcla"])
    assert vistos[-1]["votar"]["numero"] == 1 and vistos[-1]["cancion"]["id"] == "b1"
    assert p.calificar(True, 1, "me encantó", muy=True)
    t = time.perf_counter()
    assert esperar(lambda: p.estado()["cancion"].get("id") == "a2", 3) and time.perf_counter() - t < 2
    assert p.calificar(True, 1, "y sigue la frase", muy=True)                           # el comentario tardío no salta la nueva
    time.sleep(0.2)
    assert p.estado()["practica"]["numero"] == 2 and not p.saltar
    assert diario.leer(guardadas.donde(ev).parent / "escuchas.jsonl")[-1]["nota"] == "muy buena"
    assert max(p.hechas) <= 2 + p.ajustes["listas"] + 1                                 # no llena la memoria con uniones que nadie oyó


def test_entrenar_espera_el_voto_repite_y_se_puede_saltar(practica):
    p = practica()
    assert esperar(lambda: p.estado()["practica"]["espera"], 10)
    time.sleep(0.4)
    assert p.estado()["practica"]["numero"] == 1 and p.estado()["votar"]                # se queda esperando
    p.repetir()
    assert esperar(lambda: p.estado()["posicion"] < 1.0, 3) and p.estado()["votar"]     # ya la oyó: puede votar cuando quiera
    p.siguiente()
    assert esperar(lambda: p.estado()["practica"]["numero"] == 2, 3) and not p.estado()["votar"]
    assert not p.calificar(True, 2) and p.sucesos[-1][1]["codigo"] == "sin_transicion"  # todavía no se oye el cambio


def test_entrenar_avisa_si_no_hay_mas(practica):
    p = practica(cuantas=1)
    assert esperar(lambda: p.estado()["votar"], 10)
    p.calificar(False, 1)
    assert esperar(lambda: p.estado()["practica"]["agotada"], 5) and not p.estado()["cancion"]


def test_entrenar_desde_el_servicio_y_de_ahi_a_la_fiesta(servicio, monkeypatch):  # noqa: F811
    monkeypatch.setattr(servicio, "_listas", lambda fichas: [{"id": "a"}, {"id": "b"}])
    servicio.crear_uniones = lambda fichas, seguir: (union(n, 20.0) for n in range(1, 9) if seguir())
    servicio.orden("entrenar")
    assert esperar(lambda: servicio.fase == "entrenando" and servicio.ultimo().get("cancion"), 10)
    servicio.orden("pausa")
    assert servicio.pausa
    servicio.orden("siguiente")                                      # pasar de mezcla quita la pausa
    assert not servicio.pausa and esperar(lambda: servicio.ultimo()["practica"]["numero"] == 2, 5)
    vieja = servicio.vivo
    servicio.orden("empezar", inicio="x")                            # empezar la música termina el entrenamiento
    assert esperar(lambda: servicio.fase == "sonando", 20) and servicio.vivo is not vieja and not vieja.toca.is_alive()


def test_entrenar_sin_canciones_lo_dice(servicio, monkeypatch):  # noqa: F811
    monkeypatch.setattr(servicio, "_listas", lambda fichas: [])
    servicio.orden("entrenar")
    assert esperar(lambda: servicio.busca(evento="advertencia", codigo="no_entrena"), 5) and servicio.fase == "listo"


# La página de escucha

def test_muy_buena_y_guardar_desde_la_pagina(ev, tmp_path):
    import urllib.error
    import urllib.request

    import soundfile as sf

    from dj_auto import config
    from dj_auto.app.evaluar import crear_servidor

    a, b = cancion("a"), cancion("b")
    p, sesion = paso_de(a, b), config.carpeta(ev, "salidas") / "mezclas" / "entrenar-1"
    guardadas.escribir(ev, a, p, 1.0, sesion / "enteras")
    sf.write(sesion / "1-x.wav", np.zeros((FS, 2)) + 0.1, FS)
    mezcla = {"tecnica": "x", "beats": 32, "factores": {}, "a": "a", "b": "b", "ids": [a.id, b.id], "generos": ["x", "x"], "medidas": MEDIDAS}
    (sesion / "reporte.json").write_text(json.dumps({"a": "E", "b": "2", "mezclas": [mezcla | {"archivo": "1-x.wav", "entera": guardadas.clave(a, p)}, mezcla | {"archivo": "2-x.wav"}]}), "utf-8")
    sf.write(sesion / "2-x.wav", np.zeros((FS, 2)) + 0.1, FS)
    s = crear_servidor(ev, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{s.server_port}/api/"

    def post(ruta, **d):
        r = urllib.request.Request(url + ruta, json.dumps({"sesion": "entrenar-1"} | d).encode(), {"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(r).read())

    try:
        post("opinar", archivo="1-x.wav", nota="muy buena")
        assert [(x["buena"], x["muy"]) for x in aprender.recordar(ev)] == [(True, True)]
        assert post("guardar", archivo="1-x.wav") == {"guardada": True} == post("guardar", archivo="1-x.wav")
        assert len(guardadas.leer(ev)) == 1 and np.abs(guardadas.armar(ev, guardadas.leer(ev)[0], a, b, 1.0).audio - p.audio).max() < 1e-5
        assert [m["guardada"] for m in json.loads(urllib.request.urlopen(url + "sesiones").read())[0]["mezclas"]] == [True, False]
        for mal in (dict(ruta="guardar", archivo="2-x.wav"), dict(ruta="guardar", archivo="../x.wav"), dict(ruta="opinar", archivo="1-x.wav", nota="regular")):
            with pytest.raises(urllib.error.HTTPError):
                post(**mal)
    finally:
        s.shutdown()
        s.server_close()
