"""Dos canciones que la persona dijo que no van juntas."""

import copy

import numpy as np
import pytest
from test_guardadas import cancion, dj_simple, ev, paso_de, practica, votar  # noqa: F401
from test_motor import CFG
from test_servicio import canciones, empezar, servicio  # noqa: F401
from test_vivo import esperar

from dj_auto import diario
from dj_auto.motor import aprender, entrenar, estilos, guardadas, gusto, parejas
from dj_auto.motor.dj import Estado


def par(a, b, generos=("x", "x")):
    return {"a": f"Tema {a}", "b": f"Tema {b}", "ids": [a, b], "generos": list(generos)}


def test_se_marca_en_los_dos_sentidos_y_se_puede_deshacer(ev):  # noqa: F811
    assert parejas.leer(ev) == {} and not parejas.no_van(ev, "a", "b")
    parejas.marcar(ev, par("a", "b"))
    parejas.marcar(ev, par("b", "a"))                                 # la misma, al revés: no se repite
    assert parejas.no_van(ev, "a", "b") and parejas.no_van(ev, "b", "a") and not parejas.no_van(ev, "a", "c")
    assert len(diario.leer(parejas.archivo(ev))) == 1
    assert parejas.quitar(ev, ["b", "a"]) and not parejas.no_van(ev, "a", "b") and not parejas.quitar(ev, ["a", "b"])
    parejas.marcar(ev, par("a", "b"))
    assert parejas.no_van(ev, "a", "b") and len(diario.leer(parejas.archivo(ev))) == 3      # solo se agregan líneas


def test_la_mala_es_de_la_pareja_y_no_del_efecto(ev):  # noqa: F811
    igual = ("Salsa", "Salsa")
    votar(ev, [(igual, "buena", "eco y salida"), (igual, "mala", "eco y salida"), (igual, "mala", "cambio de bajo")])
    antes = gusto.por_tecnica(ev)["cambio de bajo"]
    parejas.marcar(ev, par("a3", "b3", igual))                        # el tercer voto fue culpa de sus canciones
    assert [x["no_van"] for x in aprender.recordar(ev)] == [False, False, True]
    assert antes < 0.5 and "cambio de bajo" not in gusto.por_tecnica(ev)
    buenos, malos = aprender._separar(ev, aprender.recordar(ev), lambda y: y["archivo"])
    assert buenos == ["1-eco-y-salida.wav"] and malos == ["2-eco-y-salida.wav"]      # tampoco se huye de su receta
    parejas.quitar(ev, ["a3", "b3"])
    assert gusto.por_tecnica(ev)["cambio de bajo"] == antes           # al deshacer, el voto vuelve a contar


def test_un_voto_viejo_se_reconoce_por_el_nombre(ev):  # noqa: F811
    parejas.marcar(ev, par("a", "b"))
    assert parejas.del_voto(ev, {"a": "Tema b", "b": "Tema a"}) and parejas.del_voto(ev, {"ids": ["b", "a"]})
    assert not parejas.del_voto(ev, {"a": "Tema a", "b": "Tema c"}) and not parejas.del_voto(ev, {"nota": "mala"})


def test_varias_parejas_malas_avisan_de_sus_generos(ev):  # noqa: F811
    """No decide por una sola: siguen haciendo falta varias para desconfiar de los dos géneros."""
    mal = ("Salsa", "Cumbia")
    votar(ev, [(("x", "x"), "buena", "t")] * 6 + [(mal, "buena", "t")] + [(mal, "mala", "t")] * 5)
    antes = estilos.castigo(ev, *mal)
    parejas.marcar(ev, par("a7", "b7", mal))                          # la mezcla gustó, pero dijo que no van
    assert estilos.castigo(ev, *mal) > antes and estilos.tabla(ev)[0][estilos.clave(*mal)] == (0, 6)


# El DJ

@pytest.fixture
def cfg3(ev):  # noqa: F811
    cfg = copy.deepcopy(CFG)
    cfg["rutas"] = ev["rutas"]
    return cfg


def test_el_dj_no_las_junta_solo(cfg3):
    a, b, c = cancion("a"), cancion("b"), cancion("c")
    dj = dj_simple(cfg3, [a, b, c])
    fichas, ids = dj.bib.fichas, lambda x: {f["id"] for f in x}
    assert ids(dj.opciones(a, fichas)) >= {b.id, c.id}
    parejas.marcar(cfg3, par(b.id, a.id))
    assert b.id not in ids(dj.opciones(a, fichas)) and c.id in ids(dj.opciones(a, fichas))
    assert ids(dj.opciones(a, [f for f in fichas if f["id"] == b.id])) == {b.id}             # pedida a propósito
    assert b.id in ids(dj.opciones(a, fichas, vetadas=True))                                 # último recurso: que no se calle
    assert [f["id"] for f in dj.planear(a, fichas, 0, 2)][0] == c.id


def test_marcarlas_cambia_lo_que_ya_estaba_planeado(cfg3):
    a, b, c = cancion("a"), cancion("b"), cancion("c")
    dj = dj_simple(cfg3, [a, b, c])
    primera = dj.planear(a, dj.bib.fichas, 0, 1)[0]["id"]
    parejas.marcar(cfg3, par(a.id, primera))
    assert dj.planear(a, dj.bib.fichas, 0, 1)[0]["id"] == ({b.id, c.id} - {primera}).pop()


def test_manda_lo_ultimo_que_dijo_sobre_una_guardada(cfg3, monkeypatch):
    a, b, c = cancion("a"), cancion("b"), cancion("c")
    guardadas.guardar(cfg3, a, paso_de(a, b), 1.0)
    dj = dj_simple(cfg3, [a, b, c])
    monkeypatch.setattr(dj, "buscar_paso", lambda *x, **y: "otra")
    e, sale = Estado(a, 0.7, dj.bib.fichas), guardadas.leer(cfg3)[0]["sale_s"]
    ventana = (sale - 20, sale + 20)
    assert dj.paso_normal(e, ventana, 180.0).b is b
    parejas.marcar(cfg3, par(a.id, b.id))
    assert dj.paso_normal(e, ventana, 180.0) == "otra"
    parejas.quitar(cfg3, [a.id, b.id])
    assert dj.paso_normal(e, ventana, 180.0).b is b                   # la guardada no se había borrado


def test_si_no_queda_otra_el_rescate_las_usa(cfg3, monkeypatch):
    a, b, c = cancion("a"), cancion("b"), cancion("c")
    dj, vistas = dj_simple(cfg3, [a, b, c]), []
    dj.interrumpir = lambda _: False
    monkeypatch.setattr(dj, "buscar_paso", lambda *x, **y: vistas.append(y["vetadas"]) or ("paso" if y["vetadas"] else None))
    e = Estado(a, 1.0, dj.bib.fichas)
    assert dj.rescatar(e, [dj.bib.fichas], 10.0, 180.0) is None and not any(vistas)    # sin nada marcado no se da otra vuelta
    parejas.marcar(cfg3, par(a.id, b.id))
    vistas.clear()
    assert dj.rescatar(e, [dj.bib.fichas], 10.0, 180.0) == "paso" and vistas[-1] and not any(vistas[:-1])


def test_entrenar_no_las_vuelve_a_preguntar(ev):  # noqa: F811
    fichas = [{"id": f"id{n}", "ruta": f"x/{n}.mp3", "bpm": 90 + n} for n in range(4)]
    hay = lambda: {frozenset((a["id"], b["id"])) for a, b in entrenar.parejas(ev, fichas, np.random.default_rng(1), {})}
    assert len(hay()) == 6
    parejas.marcar(ev, par("id2", "id1"))
    assert len(hay()) == 5 and frozenset(("id1", "id2")) not in hay()


# Mientras suena

def test_al_entrenar_cuenta_como_mala_y_pasa_a_la_siguiente(practica, ev):  # noqa: F811
    p = practica()
    assert esperar(lambda: p.estado()["votar"], 10)
    assert p.no_van(1) and parejas.no_van(ev, "b1", "a1")
    assert esperar(lambda: p.estado()["practica"]["numero"] == 2, 3)
    voto = diario.leer(parejas.archivo(ev).parent / "escuchas.jsonl")
    assert [(x["nota"], x["ids"]) for x in voto] == [("mala", ["a1", "b1"])]
    assert ("aviso", "no_van") in [(t, d.get("codigo")) for t, d in p.sucesos]
    assert not p.no_van(2) and p.sucesos[-1][1]["codigo"] == "sin_transicion" and len(parejas.leer(ev)) == 1


def test_respeta_el_voto_que_ya_tenia(practica, ev):  # noqa: F811
    p = practica()
    assert esperar(lambda: p.estado()["votar"], 10)
    assert p.calificar(True, 1) and p.no_van(1)
    assert [x["nota"] for x in diario.leer(parejas.archivo(ev).parent / "escuchas.jsonl")] == ["buena"] and parejas.no_van(ev, "a1", "b1")


def test_desde_la_ventana_se_marca_se_lista_y_se_quita(servicio):  # noqa: F811
    empezar(servicio)
    servicio.orden("no_van", numero=1)
    assert servicio.busca(evento="advertencia", codigo="sin_transicion") and not parejas.leer(servicio.cfg)
    servicio.orden("siguiente")
    assert esperar(lambda: servicio.ultimo().get("votar"), 30)
    servicio.orden("no_van", numero=1)
    lista = servicio.busca(evento="parejas")[-1]["lista"]
    assert len(lista) == 1 and len(lista[0]["ids"]) == 2 and lista[0]["a"].startswith("Grupo")
    assert servicio.busca(evento="aviso", codigo="no_van") and not servicio.busca(evento="error")
    servicio.orden("si_van", ids=lista[0]["ids"])
    assert servicio.busca(evento="parejas")[-1]["lista"] == [] and not parejas.leer(servicio.cfg)


def test_si_alguien_la_pide_se_avisa_y_se_pone(servicio):  # noqa: F811
    empezar(servicio)
    suena = servicio.vivo.e.a.id
    otra = "c" if suena != "c" else "d"
    parejas.marcar(servicio.cfg, par(suena, otra))
    servicio.orden("pedir", texto=f"tema {otra.upper()}")
    assert esperar(lambda: servicio.busca(evento="advertencia", codigo="no_van"), 10)
    assert len(servicio.busca(evento="advertencia", codigo="no_van")) == 1
    assert esperar(lambda: servicio.ultimo()["cancion"]["id"] == otra, 20)      # lo pidieron: se pone igual
