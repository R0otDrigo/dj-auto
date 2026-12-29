"""Las ondas en la pantalla y el modo en vivo."""

import base64
import random
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from test_ventana import app, armar, esperar  # noqa: F401

from dj_auto.app.ventana.escenario import Avance
from dj_auto.app.ventana.lateral import Tarjeta
from dj_auto.app.ventana.ondas import Dibujo, Ondas, Reloj
from dj_auto.app.ventana.textos import titulos


def onda(id="a", n=5000, paso=0.02):
    return {"id": id, "paso_s": paso, "n": n, "capas": {k: base64.b64encode(bytes(i % 200 for i in range(n))).decode() for k in ("bateria", "bajo", "melodia", "voz")},
            "unos": [k * 2.0 for k in range(50)]}


def plato(id, papel="suena", pos=10.0, v=1.0):
    return {"id": id, "nombre": f"X - {id}", "genero": "Salsa", "papel": papel, "posicion": pos, "velocidad": v, "duracion": 100.0}


def test_el_reloj_no_tiembla_ni_retrocede():
    r = Reloj()
    antes = 0.0
    for k in range(200):              # estados cada 0.25 s que llegan con hasta 60 ms de error
        t = k * 0.25
        r.poner(t + 0.06 * (-1) ** k, 1.0, t)
        for m in range(10):
            va = r.ahora(t + m * 0.025)
            assert va >= antes - 1e-9 and (k < 8 or abs(va - (t + m * 0.025)) < 0.12)
            antes = va
    r.poner(90.0, 1.0, 50.0)          # un salto de verdad se ve enseguida
    assert r.ahora(50.0) == 90.0
    r.poner(90.1, 1.0, 50.1, quieto=True)
    assert r.ahora(50.1) == r.ahora(55.0)
    r.poner(12.0, 0.0, 56.0)          # la que sigue espera en su entrada
    assert r.ahora(60.0) == 12.0


def test_cada_cancion_conserva_su_lugar(app):  # noqa: F811
    o = Ondas()
    assert not o.poner({}) and not o.poner({"platos": []})      # un motor sin ondas no las muestra
    assert o.poner({"platos": [plato("a"), plato("b", "sigue", 5, 0)], "proxima": {"faltan": 30}})
    assert o.cambio == (0, 40.0) and o.faltan() == ["a", "b"] and o.faltan() == []
    o.poner({"platos": [plato("b"), plato("c", "sigue", 5, 0)]})
    assert [c["id"] for c in o.carriles] == ["c", "b"] and o.faltan() == ["c"]
    for k in range(20):
        o.recibir(onda(f"x{k}", 50))
    assert len(o.dibujos) <= 8


def test_datos_malos_no_rompen_nada(app):  # noqa: F811
    o = Ondas()
    o.resize(900, 200)
    o.poner({"platos": [plato("a"), plato("b", "entra")]})
    o.recibir({"id": "a", "paso_s": 0.02, "n": 0, "capas": {}, "unos": []})
    o.recibir({"id": "b", "paso_s": 0.02, "n": 900, "capas": {"voz": "esto no es base64!"}, "unos": None})
    assert not o.grab().isNull()
    corta = onda("b", 10)
    corta["n"] = 4000                 # dice más de lo que trae
    assert Dibujo(corta).n == 4000


def test_pintar_es_barato(app, capsys):  # noqa: F811
    o = Ondas()
    o.grande = True
    o.resize(1884, 390)
    o.poner({"platos": [plato("a"), plato("b", "entra", 30, 1.03)]})
    t = time.perf_counter()
    for k in "ab":
        o.recibir(onda(k, 15000))
    leer = 1000 * (time.perf_counter() - t)
    o.grab()
    t = time.perf_counter()
    for _ in range(40):
        o.grab()
    cada = 1000 * (time.perf_counter() - t) / 40
    with capsys.disabled():
        print(f"\n  ondas a 1884x390, ms: preparar dos canciones de 5 min {leer:.0f}, cada cuadro {cada:.1f}")
    assert leer < 500 and cada < 20


def test_las_ondas_se_piden_una_vez_y_se_mueven(armar):  # noqa: F811
    p = armar()
    p.empezar()
    o = p.v.escenario.cartel.ondas
    assert esperar(lambda: len(o.dibujos) == 2) and o.isVisible() and p.v.escenario.height() - o.height() >= 138
    assert [x["id"] for x in p.ordenes("onda")] == ["id0", "id7"]
    assert o.cuadro.isActive()
    antes = o.relojes[0].ahora(time.monotonic())
    esperar(lambda: False, 0.5)
    assert 0.2 < o.relojes[0].ahora(time.monotonic()) - antes < 0.9
    p.tocar(p.v.mandos.b_pausa)
    assert esperar(lambda: not o.cuadro.isActive())      # en pausa no gasta


def test_el_modo_en_vivo(armar):  # noqa: F811
    p = armar()
    p.empezar()
    v, m, voto = p.v, p.v.mandos, p.v.voto
    QTest.keyClick(v, Qt.Key.Key_F11)
    assert v.en_vivo and not v.biblioteca.isVisible() and not v.b_ajustes.isVisible() and v.b_vivo.isVisible()
    assert voto.buena.isVisible() and not voto.buena.isEnabled()                # siempre en su lugar, aunque no haya qué calificar
    for ancho, alto in ((1024, 680), (1280, 800), (1920, 1080)):
        v.resize(ancho, alto)
        esperar(lambda: False, 0.2)
        assert (v.width(), v.height()) == (ancho, alto)
        for g in (m, voto):
            cosas = [w for w in g.children() if hasattr(w, "isVisible") and w.isVisible()]
            rectos = [w.geometry() for w in cosas]
            assert all(g.rect().contains(r) for r in rectos) and not any(a.intersects(b) for i, a in enumerate(rectos) for b in rectos[i + 1:])
            for w in cosas:
                if w.metaObject().className() == "QPushButton":
                    assert w.width() >= w.fontMetrics().horizontalAdvance(w.text()) and w.height() >= 40, w.text()
    x = voto.buena.geometry()
    p.tocar(m.b_mezclar)
    assert esperar(voto.buena.isEnabled) and voto.buena.geometry() == x         # al activarse no se corre de donde estaba
    p.tocar(voto.buena)
    assert esperar(lambda: p.ordenes("votar")) and voto.guarda.isEnabled() and not voto.buena.isEnabled()
    p.tocar(voto.guarda)
    assert esperar(lambda: p.ordenes("guardar")) and not voto.guarda.isEnabled()
    # Pedir una canción y volver, sin salir del modo
    p.tocar(m.b_pedir)
    assert v.biblioteca.isVisible() and v.cola.isVisibleTo(v.columna)
    QTest.keyClicks(v.biblioteca.buscar, "cancion numero 22")
    QTest.keyClick(v.biblioteca.buscar, Qt.Key.Key_Return)
    assert esperar(lambda: p.ordenes("pedir"))
    for _ in range(2):
        QTest.keyClick(v, Qt.Key.Key_Escape)
    assert not v.biblioteca.isVisible() and v.en_vivo
    assert esperar(lambda: v.avisos.tarjetas and v.columna.isVisible())          # un aviso se ve también aquí
    QTest.keyClick(v, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not v.en_vivo and v.biblioteca.isVisible() and v.b_ajustes.isVisible() and all(b.isVisible() for b in m.grupo.buttons())
    assert v.columna.width() == 296 and not m.b_pedir.isVisible()


def test_entrenar_desde_el_modo_en_vivo(armar):  # noqa: F811
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.tocar(p.v.b_vivo)
    p.tocar(p.v.mandos.b_entrenar)
    assert esperar(lambda: p.v.fase == "entrenando" and p.v.escenario.cartel.ondas.isVisible())
    p.tocar(p.v.mandos.b_repetir)
    assert esperar(p.v.voto.mala.isEnabled)
    p.tocar(p.v.voto.mala)
    assert esperar(lambda: p.ordenes("votar"))


def cortados(v) -> list[str]:
    """Botones que no se ven enteros: fuera de la ventana, encimados con otro o con el texto cortado."""
    zona, r = v.centralWidget(), []
    botones = [b for b in zona.findChildren(QPushButton) if b.isVisible() and not isinstance(b.parent(), Tarjeta)]
    todos = [(b, b.rect().translated(b.mapTo(zona, QPoint(0, 0)))) for b in botones + [b for t in v.avisos.tarjetas for b in t.botones if b.isVisible()]]
    for k, (b, x) in enumerate(todos):
        if not zona.rect().contains(x):
            r.append(f"fuera: {b.text()}")
        if b.width() < b.fontMetrics().horizontalAdvance(b.text()) or b.height() < b.fontMetrics().height():
            r.append(f"cortado: {b.text()}")
        if b.visibleRegion().boundingRect() != b.rect():
            r.append(f"tapado: {b.text()}")
        r += [f"encimados: {b.text()} y {otro.text()}" for otro, y in todos[k + 1:] if x.intersects(y)]
    return r


@pytest.mark.parametrize("letra", [1.0, 1.3])
def test_en_mosaico_nada_se_corta(armar, letra):  # noqa: F811
    """Hyprland y otros deciden el tamaño sin mirar el mínimo de la ventana."""
    p = armar()
    p.v.agrandar(letra)
    malos = []

    def mirar(que):
        for ancho, alto in ((995, 588), (820, 1190), (995, 480), (640, 440), (1280, 800)):
            for vivo in (False, True):
                p.v.vivir(vivo)
                p.v.resize(ancho, alto)
                esperar(lambda: False, 0.06)
                malos.extend((que, ancho, alto, vivo, x) for x in cortados(p.v))
                if (p.v.width(), p.v.height()) != (ancho, alto):
                    malos.append((que, ancho, alto, vivo, "no llega a ese tamaño"))

    assert esperar(lambda: p.v.fase == "listo")
    mirar("listo")
    p.empezar()
    mirar("suena")
    p.v.pedir("id22", "id22")
    assert esperar(lambda: any(t.botones for t in p.v.avisos.tarjetas))
    mirar("aviso")
    p.v.motor.enviar("siguiente")
    assert esperar(lambda: p.v.voto.activa)
    mirar("voto")
    assert not malos, malos


def test_la_lista_se_abre_cuando_no_hay_alto(armar):  # noqa: F811
    p = armar()
    p.empezar()
    p.v.resize(800, 450)
    esperar(lambda: False, 0.1)
    assert not p.v.biblioteca.isVisible() and p.v.mandos.b_pedir.isVisible() and p.v.b_mas.isVisible()
    p.tocar(p.v.mandos.b_pedir)
    assert esperar(lambda: p.v.biblioteca.isVisible() and p.v.biblioteca.vista.height() > 100)
    p.v.resize(1280, 800)
    esperar(lambda: False, 0.1)
    assert p.v.biblioteca.isVisible() and p.v.escenario.isVisible() and not p.v.mandos.b_pedir.isVisible() and not p.v.b_mas.isVisible()
    p.v._llenar_menu()
    assert {"Ajustes", "Ritmo: rápido"} <= {a.text() for a in p.v.menu.actions()}


@pytest.mark.parametrize("sucio, limpio", [
    ("ROSSY WAR, ADA CHURA Y RUTH KARINA - CURANDERO DE AMOR (Tito Mauri) VIDEO OFICIAL", ("ROSSY WAR, ADA CHURA Y RUTH KARINA", "CURANDERO DE AMOR")),
    ("GRUPO5 - Grupo 5, Agua Marina - El Teléfono (En Vivo - Noche de Oro)", ("Grupo 5, Agua Marina", "El Teléfono (En Vivo - Noche de Oro)")),
    ("Avicii - Wake Me Up (Official Video)", ("Avicii", "Wake Me Up")),
    ("X - Lejos (Remix) Video Oficial HD", ("X", "Lejos (Remix)")),
    ("X - Lejos (Una Historia)", ("X", "Lejos (Una Historia)")),
    ("X - Lejos | Letra", ("X", "Lejos")),
    ("X - Video", ("X", "Video")),
    ("X - Music Is Full", ("X", "Music Is Full")),
    ("X - Con letra y todo", ("X", "Con letra y todo")),
    ("X - En vivo", ("X", "En vivo")),
])
def test_los_titulos_se_muestran_limpios(sucio, limpio):
    assert titulos(sucio) == limpio


def test_el_borde_no_salta_ni_retrocede(app):  # noqa: F811
    """Una mezcla de 12 s con estados que llegan entre 50 y 600 ms tarde."""
    azar, a, t0 = random.Random(3), Avance(0.0), 100.0
    llegan = sorted((t0 + k * 0.25 + azar.uniform(0.05, 0.6), k * 0.25) for k in range(49))
    antes, pasos, k = 0.0, [], 0
    for n in range(int(12.8 / 0.016)):
        t = t0 + n * 0.016
        while k < len(llegan) and llegan[k][0] <= t:
            a.poner(round(min(1.0, llegan[k][1] / 12), 3), t, 50 + llegan[k][1])
            k += 1
        va = a.ahora(t)
        assert va >= antes
        pasos.append(va - antes)
        antes = va
        if n * 0.016 > 3:
            assert abs(va - min(1.0, n * 0.016 / 12)) < 0.06
    assert max(pasos) < 5 * 0.016 / 12          # nunca más de 5 cuadros de avance en uno
    a.cerrar(t)
    assert a.ahora(t + 1) == 1


def test_la_que_entra_espera_quieta_y_arranca_sin_salto():
    r = Reloj()
    for k in range(12):
        r.poner(0.0, 0.0, k * 0.25)
        assert r.ahora(k * 0.25 + 0.2) == 0
    antes = 0.0
    r.poner(0.9, 1.04, 3.0)                       # el primer aviso de que ya corre llega tarde
    for n in range(300):
        va = r.ahora(3.0 + n * 0.016)
        assert 0 <= va - antes < 0.05
        antes = va
    assert abs(antes - (0.9 + 1.04 * 299 * 0.016)) < 0.15


def test_la_mezcla_corre_aunque_todo_cambie(armar):  # noqa: F811
    """Estados irregulares, cambio de modo, tamaños, pausa y final, mientras se mezcla."""
    p = armar(1500)
    p.empezar()
    v, c = p.v, p.v.escenario.cartel
    v.motor.enviar("irregular", de=0.05, a=0.6)
    v.motor.enviar("mezclar", dura=5)
    assert esperar(lambda: c.clave == ("id0", "id7", True) and 0.1 < c.avance.ahora(time.monotonic()) < 0.9)
    antes, malos = [c.avance.ahora(time.monotonic())], []

    def mira():
        if c.clave == ("id0", "id7", True):
            ya = c.avance.ahora(time.monotonic())
            if ya < antes[0]:
                malos.append((antes[0], ya))
            antes[0] = ya

    c.cuadro.timeout.connect(mira)
    for k in range(20):                            # como arrastrar el borde de la ventana
        v.resize(900 + 40 * k, 560 + 25 * k)
        if k % 5 == 0:
            v.vivir(not v.en_vivo)
        esperar(lambda: False, 0.02)
    p.tocar(v.mandos.b_pausa)
    assert esperar(lambda: c.vista.get("pausa") and not c.cuadro.isActive())
    quieto = c.avance.ahora(time.monotonic())
    esperar(lambda: False, 0.2)
    assert c.avance.ahora(time.monotonic()) == quieto
    p.tocar(v.mandos.b_pausa)
    assert esperar(lambda: c.clave and c.clave[0] == "id7" and not c.pendiente, 12) and not malos
    assert esperar(lambda: c.antes is None and c.vuelve is None, 3)


def test_si_el_motor_muere_a_media_mezcla(armar):  # noqa: F811
    p = armar()
    p.empezar()
    c = p.v.escenario.cartel
    p.v.motor.enviar("mezclar", dura=8)
    assert esperar(lambda: c.clave and c.clave[2])
    p.v.motor.enviar("morir")
    assert esperar(lambda: p.v.rescate and p.v.escenario.currentWidget() is p.v.escenario.mensaje) and not c.cuadro.isActive()
    assert esperar(lambda: p.v.fase == "sonando" and c.clave and not c.clave[2])


def test_los_nombres_no_se_dibujan_en_cada_cuadro(armar, monkeypatch):  # noqa: F811
    p = armar()
    p.empezar()
    c = p.v.escenario.cartel
    p.v.motor.enviar("mezclar", dura=20)
    assert esperar(lambda: c.clave and c.clave[2] and c.antes is None)
    esperar(lambda: False, 0.4)
    veces = []
    monkeypatch.setattr(c, "_titulo", lambda *x: veces.append(x) or 0)
    x0 = c._borde(c.width(), time.monotonic())[0]
    esperar(lambda: False, 0.5)
    assert not veces and c._borde(c.width(), time.monotonic())[0] < x0
