"""La ventana con un motor de mentira en otro proceso: órdenes, avisos, votos, fallas, cierre y 500 canciones o más."""

import json
import os
import sys
import time
from pathlib import Path

import psutil
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", ""), "Fonts"))   # sin esto mide con letras que no existen

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dj_auto import ajustes, config  # noqa: E402
from dj_auto.app.ventana import estilo, textos  # noqa: E402
from dj_auto.app.ventana.principal import Ventana  # noqa: E402

FALSO = str(Path(__file__).with_name("motor_falso.py"))
TAREAS = str(Path(__file__).with_name("tareas_falsas.py"))


@pytest.fixture(scope="session")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyle("Fusion")
    return a


def esperar(condicion, segundos=10):
    limite = time.perf_counter() + segundos
    while time.perf_counter() < limite:
        QApplication.processEvents()
        if condicion():
            return True
        time.sleep(0.005)
    return False


class Prueba:
    def __init__(self, tmp_path, cuantas):
        self.anota = tmp_path / "ordenes.jsonl"
        self.cfg = config.cargar()
        self.v = Ventana(self.cfg, [sys.executable, "-X", "utf8", FALSO, str(self.anota), str(cuantas)], [sys.executable, "-c", "pass"], [sys.executable, "-X", "utf8", TAREAS])
        self.v.confirmar = False
        self.v.show()

    def ordenes(self, nombre):
        lineas = self.anota.read_text("utf-8").splitlines() if self.anota.exists() else []
        return [x for x in map(json.loads, lineas) if x["orden"] == nombre]

    def tocar(self, boton):
        assert boton.isVisible() and boton.isEnabled(), boton.text()
        QTest.mouseClick(boton, Qt.MouseButton.LeftButton)

    def avisos(self):
        return [t.texto for t in self.v.avisos.tarjetas]

    def empezar(self):
        assert esperar(lambda: self.v.fase == "listo" and self.v.mandos.b_empezar.isEnabled())
        self.tocar(self.v.mandos.b_empezar)
        assert esperar(lambda: self.v.fase == "sonando")


@pytest.fixture
def armar(app, tmp_path, monkeypatch):
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path))
    hechas = []

    def crear(cuantas=60):
        hechas.append(Prueba(tmp_path, cuantas))
        return hechas[-1]

    yield crear
    for p in hechas:
        p.v.motor.matar()
        for d in p.v.trabajos:
            d.proceso.matar()
        p.v.mejoras.mirar.matar()
        p.v.cerrando = True
        p.v.close()
        p.v.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_sin_canciones_explica_que_hacer(armar):
    p = armar(0)
    assert esperar(lambda: p.v.escenario.mensaje.titulo.text() == "Primero, tu música")
    assert p.v.escenario.mensaje.boton.text() == "Agregar música" and not p.v.mandos.b_empezar.isEnabled()
    p.tocar(p.v.escenario.mensaje.boton)
    assert p.v.agregar.isVisible()


def test_empezar_pedir_y_advertencia(armar):
    p = armar()
    p.empezar()
    assert p.ordenes("empezar") == [{"orden": "empezar", "inicio": "Cumbia", "ritmo": "normal"}]
    assert p.v.escenario.currentWidget() is p.v.escenario.cartel and "Canción número 7" in p.v.escenario.cartel.accessibleName()
    b = p.v.biblioteca
    assert b.accion.text() == "Pedir Cumbia"
    # Buscar sin tildes, en todos los géneros, y pedir con el botón de la fila
    QTest.keyClicks(b.buscar, "cancion numero 22")
    assert [c["id"] for c in b.modelo.visibles] == ["id22"]
    fila = b.vista.visualRect(b.modelo.index(0))
    boton = b.fila._boton(fila, True)
    QTest.mouseClick(b.vista.viewport(), Qt.MouseButton.LeftButton, pos=boton.center())
    assert esperar(lambda: p.v.avisos.tarjetas)
    assert p.ordenes("pedir")[-1] == {"orden": "pedir", "id": "id22"}
    assert esperar(lambda: any("no se puede mezclar" in t for t in p.avisos()))     # es Bachata: el motor falso la rechaza
    assert p.v.avisos.tarjetas[0].tipo == "advertencia" and p.v.avisos.isVisible()
    assert esperar(lambda: b.modelo.marcas.get("id22") == "Pedida")
    # Un género entero
    b.buscar.clear()
    p.tocar(b.accion)
    assert esperar(lambda: p.ordenes("pedir")[-1] == {"orden": "pedir", "texto": "Cumbia"})
    assert esperar(lambda: p.v.cola.antes and len(p.v.cola.antes[0]) == 2)
    p.v.cola.quitar.emit(1)
    assert esperar(lambda: len(p.v.cola.antes[0]) == 1)
    # Algo que no existe
    p.v.pedir("Vals")
    assert esperar(lambda: any("No encuentro" in t for t in p.avisos()))


def test_un_pedido_que_no_combina_ofrece_opciones(armar):
    p = armar()
    p.empezar()
    botones = lambda: next((t.botones for t in p.v.avisos.tarjetas if t.pedido), [])
    dicen = lambda: [b.accessibleName() for b in botones()]
    p.v.pedir("id22", "id22")      # Bachata: el motor falso la rechaza
    assert esperar(lambda: dicen() == ["Primero Canción número 12", "Ponerla igual", "Seguir sin el pedido"])
    QApplication.processEvents()
    assert all(b.isVisible() and b.text() for b in botones())
    for ancho, alto, letra in ((1280, 800, 1.0), (1024, 680, 1.0), (1024, 680, 1.3)):     # entera en cualquier tamaño
        p.v.resize(ancho, alto)
        p.v.agrandar(letra)
        esperar(lambda: False, 0.3)
        t = p.v.avisos.tarjetas[0]
        assert t.cuerpo.height() >= t.cuerpo.heightForWidth(t.cuerpo.width()), (ancho, letra)
        assert all(b.height() >= b.sizeHint().height() for b in t.botones), (ancho, letra)
        assert t.mapTo(p.v, QPoint(0, t.height())).y() <= p.v.height(), (ancho, letra)
    p.tocar(botones()[1])
    assert esperar(p.v.cola.isVisible)
    assert esperar(lambda: p.ordenes("igual") == [{"orden": "igual", "n": 1}]) and not botones()
    assert esperar(lambda: p.v.cola.antes and p.v.cola.antes[0] and dict(p.v.cola.antes[0][0]).get("igual"))
    p.v.pedir("id4", "id4")        # otra Bachata: primero la recomendada, y el pedido sigue en la lista
    assert esperar(lambda: botones() and botones()[0].isVisible())
    p.tocar(botones()[0])
    assert esperar(lambda: p.ordenes("antes") == [{"orden": "antes", "n": 2, "id": "id12"}])
    assert esperar(lambda: [dict(x)["n"] for x in p.v.cola.antes[0]] == [3, 1, 2])
    p.v.pedir("id10", "id10")      # y si se quita el pedido, la pregunta desaparece
    assert esperar(botones) and esperar(lambda: any(t.vista for t in p.v.avisos.tarjetas))
    n = next(t.pedido for t in p.v.avisos.tarjetas if t.pedido)
    p.v.cola.quitar.emit(n)
    assert esperar(lambda: not botones())


def test_calificar_con_boton_atajo_y_comentario(armar):
    p = armar()
    p.empezar()
    voto = p.v.voto
    alto = voto.height()
    assert not voto.buena.isVisible()
    p.tocar(p.v.mandos.b_mezclar)
    assert esperar(voto.buena.isVisible)
    assert "Canción número 0" in voto.pregunta.text() and voto.height() == alto   # aparece sin mover nada
    p.tocar(voto.mala)
    assert esperar(lambda: p.ordenes("votar")) and p.ordenes("votar")[0] == {"orden": "votar", "numero": 1, "buena": False, "comentario": ""}
    assert not voto.buena.isVisible() and voto.comentario.isVisible()
    QTest.keyClicks(voto.comentario, "corta la voz")
    QTest.keyClick(voto.comentario, Qt.Key.Key_Return)
    assert esperar(lambda: len(p.ordenes("votar")) == 2) and p.ordenes("votar")[1]["comentario"] == "corta la voz" and not p.ordenes("votar")[1]["buena"]
    # Otra mezcla: se escribe antes y se vota con el teclado
    voto.preguntar({"numero": 2, "a": "x - y", "b": "x - z", "tecnica": "inventada"})
    QTest.keyClicks(voto.comentario, "genial")
    QTest.keyClick(p.v, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
    assert esperar(lambda: len(p.ordenes("votar")) == 3) and p.ordenes("votar")[2] == {"orden": "votar", "numero": 2, "buena": True, "comentario": "genial"}
    # Y una que no se quiere calificar no vuelve a aparecer
    tres = {"numero": 3, "a": "x - y", "b": "x - z", "tecnica": "inventada"}
    voto.preguntar(tres)
    p.tocar(voto.no)
    voto.preguntar(tres)
    assert not voto.buena.isVisible()


def test_muy_buena_y_guardar(armar):
    p = armar()
    p.empezar()
    voto = p.v.voto
    p.tocar(p.v.mandos.b_mezclar)
    assert esperar(voto.muy.isVisible) and not voto.guarda.isVisible()
    p.tocar(voto.muy)
    assert esperar(lambda: p.ordenes("votar")) and p.ordenes("votar")[0] == {"orden": "votar", "numero": 1, "buena": True, "comentario": "", "muy": True}
    assert not voto.muy.isVisible() and voto.guarda.isVisible()          # se ofrece después de votarla buena
    p.tocar(voto.guarda)
    assert esperar(lambda: p.ordenes("guardar") == [{"orden": "guardar", "numero": 1}]) and not voto.guarda.isEnabled()
    assert esperar(lambda: any(t.startswith("Guardada") for t in p.avisos()))
    p.tocar(p.v.b_aprendio)
    d = p.v.aprendido
    quitar = lambda: [b for b in d.findChildren(type(voto.muy)) if b.text() == "Quitar" and b.isVisible()]
    assert esperar(lambda: len(quitar()) == 1)
    p.tocar(quitar()[0])
    assert esperar(lambda: p.ordenes("olvidar") == [{"orden": "olvidar", "clave": "k1"}]) and esperar(lambda: not quitar())


def test_una_mala_no_ofrece_guardarse(armar):
    p = armar()
    p.empezar()
    p.tocar(p.v.mandos.b_mezclar)
    assert esperar(p.v.voto.mala.isVisible)
    p.tocar(p.v.voto.mala)
    assert not p.v.voto.guarda.isVisible()


def test_no_van_juntas_se_marca_y_se_deshace(armar):
    p = armar()
    p.empezar()
    voto = p.v.voto
    p.tocar(p.v.mandos.b_mezclar)
    assert esperar(voto.pareja.isVisible)
    p.tocar(voto.pareja)
    assert esperar(lambda: p.ordenes("no_van") == [{"orden": "no_van", "numero": 1}]) and not p.ordenes("votar")     # la mala la anota el motor
    assert not voto.pareja.isVisible() and not voto.guarda.isVisible() and "no van juntas" in voto.pregunta.text()
    QTest.keyClicks(voto.comentario, "una es muy triste")                  # el porqué va con el voto, como siempre
    QTest.keyClick(voto.comentario, Qt.Key.Key_Return)
    assert esperar(lambda: p.ordenes("votar") == [{"orden": "votar", "numero": 1, "buena": False, "comentario": "una es muy triste"}])
    p.tocar(p.v.b_aprendio)
    d = p.v.aprendido
    quitar = lambda: [b for b in d.findChildren(type(voto.muy)) if b.text() == "Quitar" and b.isVisible()]
    assert esperar(lambda: len(quitar()) == 1)
    p.tocar(quitar()[0])
    assert esperar(lambda: p.ordenes("si_van") == [{"orden": "si_van", "ids": ["id3", "id4"]}]) and esperar(lambda: not quitar())


def test_no_van_juntas_tambien_despues_de_una_mala(armar):
    p = armar()
    p.empezar()
    voto = p.v.voto
    p.tocar(p.v.mandos.b_mezclar)
    assert esperar(voto.mala.isVisible)
    p.tocar(voto.mala)
    assert voto.pareja.isVisible() and not voto.guarda.isVisible()
    p.tocar(voto.pareja)
    assert esperar(lambda: p.ordenes("no_van") == [{"orden": "no_van", "numero": 1}])
    voto.preguntar({"numero": 2, "a": "x - y", "b": "x - z", "tecnica": "inventada"})
    p.tocar(voto.buena)
    assert not voto.pareja.isVisible() and voto.guarda.isVisible()         # si gustó, lo que se ofrece es guardarla


def test_la_pantalla_de_entrenar(armar):
    p = armar()
    m, voto = p.v.mandos, p.v.voto
    assert esperar(lambda: p.v.fase == "listo") and m.b_entrenar.isVisible()
    p.tocar(m.b_entrenar)
    assert "Armando" in p.v.escenario.mensaje.titulo.text()
    assert esperar(lambda: p.v.fase == "entrenando")
    assert p.ordenes("entrenar") and p.v.escenario.currentWidget() is p.v.escenario.cartel and "número 4" in p.v.escenario.cartel.accessibleName()
    assert m.b_repetir.isVisible() and m.b_mezclar.text() == "Siguiente" and not m.b_empezar.isVisible() and not m.b_entrenar.isVisible()
    assert not any(b.isVisible() for b in m.grupo.buttons())
    p.tocar(m.b_repetir)                                                   # el motor falso termina la unión
    assert esperar(voto.buena.isVisible) and p.v.escenario.currentWidget() is p.v.escenario.mensaje
    p.tocar(voto.no)                                                       # sin calificar, pasa a la siguiente
    assert esperar(lambda: p.ordenes("siguiente"))
    p.tocar(m.b_parar)                                                     # aquí no hay fiesta que cuidar: un toque basta
    assert esperar(lambda: p.v.fase == "listo") and m.b_entrenar.isVisible() and all(b.isVisible() for b in m.grupo.buttons())


def test_pausa_volumen_ritmo_y_parar_con_dos_toques(armar):
    p = armar()
    p.empezar()
    p.v.setFocus()
    QTest.keyClick(p.v, Qt.Key.Key_Space)
    assert esperar(lambda: p.v.mandos.b_pausa.text() == "Seguir")
    p.tocar(p.v.mandos.b_pausa)
    assert esperar(lambda: p.v.mandos.b_pausa.text() == "Pausa") and len(p.ordenes("seguir")) == 1
    QTest.keyClick(p.v, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
    assert esperar(lambda: p.ordenes("volumen")) and p.ordenes("volumen")[-1]["valor"] == 0.75
    p.tocar(next(b for b in p.v.mandos.grupo.buttons() if b.clave == "rapido"))
    assert esperar(lambda: p.ordenes("ritmo") == [{"orden": "ritmo", "nombre": "rapido"}]) and ajustes.leer()["ritmo"] == "rapido"
    assert esperar(lambda: ajustes.leer()["volumen"] == 75, 3)
    p.tocar(p.v.mandos.b_parar)
    assert not esperar(lambda: p.ordenes("parar"), 0.3)
    p.tocar(p.v.mandos.b_parar)
    assert esperar(lambda: p.v.fase == "listo") and p.v.mandos.b_empezar.isVisible()


def test_si_el_motor_muere_vuelve_solo_y_si_muere_otra_vez_pregunta(armar):
    p = armar()
    p.empezar()
    nombre = p.v._nombre(p.v.estado["cancion"]["id"])
    p.v.motor.enviar("morir")
    m = p.v.escenario.mensaje
    assert esperar(lambda: p.v.rescate == nombre) and not p.v.caido          # la canción sigue en el proceso del sonido
    assert m.titulo.text() == "Vuelvo en unos segundos" and f"{nombre} sigue sonando" in m.detalle.text()
    assert esperar(lambda: p.v.fase == "sonando") and len(p.ordenes("empezar")) == 2 and not p.v.rescate
    assert p.ordenes("empezar")[1]["inicio"] == "Cumbia"
    p.v.motor.enviar("morir")
    assert esperar(lambda: p.v.caido)
    m = p.v.escenario.mensaje
    assert m.titulo.text() == "El motor se detuvo" and m.isVisible() and "Reinícialo" in m.detalle.text()
    assert m.otro.text() == "Reiniciar y seguir con Cumbia"
    p.tocar(m.otro)
    assert esperar(lambda: p.v.fase == "sonando") and len(p.ordenes("empezar")) == 3 and not p.v.caido


def test_si_el_motor_se_traba_avisa_y_si_vuelve_sigue(armar):
    p = armar()
    p.v.app["sin_respuesta_s"] = 1
    p.empezar()
    p.v.motor.enviar("trabarse")
    antes = p.v.estado["posicion"]
    assert esperar(lambda: p.v.escenario.cartel.e["posicion"] > antes + 0.5, 3)     # los relojes siguen: la música también
    assert esperar(lambda: p.v.caido, 8) and p.v.motor.vivo()
    p.v.motor.enviar("quitar", n=1)
    p.v.al_suceso({"evento": "estado", "fase": "listo"})
    assert not p.v.caido


def test_cerrar_no_deja_procesos(armar):
    p = armar()
    p.empezar()
    yo = psutil.Process()
    motor = [x for x in yo.children(recursive=True) if any("motor_falso" in a for a in x.cmdline())]
    assert motor
    t = time.perf_counter()
    p.v.close()
    assert not p.v.isVisible() and time.perf_counter() - t < 0.5       # la ventana se va al instante
    assert esperar(lambda: not p.v.motor.vivo(), 10) and p.ordenes("cerrar")
    _, vivos = psutil.wait_procs(motor, 5)
    assert not vivos


def test_muchas_canciones_sin_trabas(armar, capsys):
    p = armar(1500)
    assert esperar(lambda: len(p.v.canciones) == 1500)
    b, medidas = p.v.biblioteca, {}

    def medir(nombre, como, veces=1):
        t = time.perf_counter()
        for _ in range(veces):
            como()
            QApplication.processEvents()
        medidas[nombre] = 1000 * (time.perf_counter() - t) / veces

    medir("cargar 1500", lambda: b.cargar(p.v.canciones), 3)
    b.generos.setCurrentRow(0)
    assert len(b.modelo.visibles) == 1500
    for s in range(1, 17):
        medir(f"letra {s}", lambda s=s: b.buscar.setText("cancion numero 1"[:s]))
    b.buscar.clear()
    barra = b.vista.verticalScrollBar()
    pasos = iter(range(0, barra.maximum(), max(1, barra.maximum() // 60)))
    medir("cada paso al deslizar", lambda: (barra.setValue(next(pasos)), b.vista.viewport().repaint()), 60)
    p.empezar()
    medir("cada estado del motor", lambda: p.v.al_suceso(p.v.estado), 50)
    peor = max(v for k, v in medidas.items() if k.startswith("letra"))
    with capsys.disabled():
        print(f"\n  1500 canciones, ms: cargar {medidas['cargar 1500']:.0f}, letra más lenta {peor:.1f}, "
              f"deslizar {medidas['cada paso al deslizar']:.1f}, estado {medidas['cada estado del motor']:.1f}")
    assert medidas["cargar 1500"] < 250 and peor < 60 and medidas["cada paso al deslizar"] < 33 and medidas["cada estado del motor"] < 33


def test_todo_cabe_en_el_tamano_minimo(armar):
    """Ningún botón queda cortado ni encimado, con la letra normal y con la más grande."""
    p = armar()
    p.empezar()
    p.tocar(p.v.mandos.b_mezclar)
    assert esperar(p.v.voto.buena.isVisible)
    for ancho, alto in ((1024, 680), (1280, 800)):
        for letra in (1.0, 1.3):
            p.v.agrandar(letra)
            p.v.resize(ancho, alto)
            QApplication.processEvents()
            assert (p.v.width(), p.v.height()) == (ancho, alto), letra
            for grupo in (p.v.mandos, p.v.voto):
                cosas = [w for w in grupo.children() if hasattr(w, "isVisible") and w.isVisible()]
                rectos = [w.geometry() for w in cosas]
                assert all(grupo.rect().contains(r) for r in rectos)
                assert not any(a.intersects(b) for i, a in enumerate(rectos) for b in rectos[i + 1:])
                for w in cosas:
                    if hasattr(w, "text") and w.metaObject().className() == "QPushButton":
                        assert w.width() >= w.fontMetrics().horizontalAdvance(w.text()), w.text()
            b = p.v.biblioteca
            assert b.accion.width() >= b.accion.fontMetrics().horizontalAdvance(b.accion.text()) and b.buscar.width() >= 150
            assert not b.titulo.isVisible() or b.titulo.width() >= b.titulo.sizeHint().width()
            q = p.v.voto.pregunta
            assert q.height() >= q.heightForWidth(q.width()), (ancho, letra)
            assert p.v.biblioteca.vista.height() > 150 and p.v.escenario.height() >= 190


def test_los_colores_se_leen(app):
    def luz(c):
        r = [int(c[i: i + 2], 16) / 255 for i in (1, 3, 5)]
        r = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in r]
        return 0.2126 * r[0] + 0.7152 * r[1] + 0.0722 * r[2]

    contraste = lambda a, b: (max(luz(a), luz(b)) + 0.05) / (min(luz(a), luz(b)) + 0.05)
    assert min(contraste(estilo.NEGRO, t) for t in estilo.TINTAS) > 6.5
    assert contraste(estilo.PAPEL, estilo.FONDO) > 12 and contraste(estilo.TENUE, estilo.ALTO) > 6


def test_cada_aviso_del_motor_tiene_su_frase():
    """Todo código que el motor puede enviar se entiende en la pantalla."""
    import re

    d = {"pedido": "Cumbia", "cancion": "Rakata", "cuantas": 3, "intentos": 1, "sale": "Salsa", "entra": "Cumbia", "buenas": 0, "total": 4, "de": 98, "a": 129}
    codigo = "".join((config.RAIZ / "src" / "dj_auto" / "motor" / f"{n}.py").read_text("utf-8") for n in ("vivo", "servicio"))
    vistos = set(re.findall(r'(?:evento|emitir)\("(aviso|advertencia|error)", codigo="(\w+)"', codigo))
    assert len(vistos) > 12
    for tipo, c in vistos - {("aviso", "paro")}:
        assert textos.frase({"evento": tipo, "codigo": c} | d), (tipo, c)


def test_progreso_al_agregar_musica(armar):
    p = armar()
    a = p.v.agregar
    p.v.abrir_agregar()
    a.trabajando = True
    a.al_suceso({"evento": "progreso", "n": 3, "total": 40, "hechas": 2, "cancion": "01 - Avicii - Wake Me Up", "etapa": "capas", "faltan_s": 1500})
    assert a.linea.text() == "2 de 40 listas. Faltan unos 25 min." and a.detalle.text() == "Separando voz e instrumentos: Wake Me Up"
    for x in (a.b_carpeta, a.b_parar, *a.findChildren(type(a.linea))):      # ningún texto cortado
        assert not x.isVisible() or x.height() >= (x.heightForWidth(x.width()) if x.hasHeightForWidth() else x.sizeHint().height()), x.text()
    assert esperar(lambda: p.v.trabajo.text() == "Preparando música: 2 de 40" and p.v.trabajo.isVisible())
    a.al_suceso({"evento": "fin", "motivo": "listo", "nuevas": 39, "ya": 0, "errores": [{"cancion": "rota", "texto": "está en silencio"}]})
    assert "39 canciones nuevas" in a.linea.text() and "rota: está en silencio" in a.detalle.text() and not p.v.trabajo.isVisible()
    assert esperar(lambda: p.ordenes("recargar"), 6)       # el motor recibe las nuevas sin parar la música


def test_preparar_por_genero_y_por_tandas(armar):
    p = armar()
    a, enviado = p.v.agregar, []
    p.v.abrir_agregar()
    a.c_cuantas.setCurrentIndex(1)
    a.empezar()
    assert a.proceso.orden[-4:] == ["--primero", "", "--cuantas", "10"]
    assert esperar(lambda: not a.trabajando)       # el proceso de mentira termina enseguida
    a.trabajando, a.proceso.enviar = True, lambda orden, **d: enviado.append((orden, d))
    a.al_suceso({"evento": "hay", "generos": [{"genero": "Cumbia", "faltan": 12, "listas": 3}, {"genero": "Rock", "faltan": 0, "listas": 9}, {"genero": "Salsa", "faltan": 40, "listas": 0}]})
    assert [a.c_primero.itemText(n) for n in range(a.c_primero.count())] == ["Un poco de cada género", "Cumbia (faltan 12)", "Salsa (faltan 40)"]
    a.c_primero.setCurrentIndex(2)
    a.c_primero.activated.emit(2)
    a.c_cuantas.activated.emit(1)
    assert enviado == [("primero", {"genero": "Salsa"}), ("cuantas", {"n": 10})]
    a.al_suceso({"evento": "hay", "generos": [{"genero": "Salsa", "faltan": 30, "listas": 10}]})
    assert a.c_primero.currentData() == "Salsa"     # lo elegido se conserva
    a.al_suceso({"evento": "fin", "motivo": "listo", "nuevas": 10, "ya": 0, "faltan": 42, "errores": []})
    assert a.linea.text() == "Listo: 10 canciones nuevas para mezclar. Faltan 42: toca Buscar nuevas para seguir."


def test_lo_que_aprendio_y_ajustes(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.tocar(p.v.b_aprendio)
    assert esperar(lambda: "109" in p.v.aprendido.frase.text())
    p.tocar(p.v.b_ajustes)
    assert esperar(lambda: p.v.ajustes.c_aparato.count() == 3)
    p.v.ajustes.c_aparato.setCurrentIndex(2)
    p.v.ajustes.c_aparato.activated.emit(2)
    assert esperar(lambda: p.ordenes("salida") == [{"orden": "salida", "aparato": "Parlante Bluetooth"}]) and ajustes.leer()["salida"] == "Parlante Bluetooth"
    p.v.cambiar_letra(1.3)
    assert ajustes.leer()["texto"] == 1.3 and p.v.ajustes.c_letra.currentText() == "Muy grande"
    assert QPoint(0, 0) == p.v.centralWidget().pos()

def test_llevar_a_otra_pc(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.tocar(p.v.b_otra_pc)
    d = p.v.otra_pc
    assert d.isVisible() and "lleva tu música adentro" in d.aviso.text() and d.c_genero.itemText(0) == "Todas (60)"
    d.c_modo.setCurrentIndex(2)
    assert "no lleva música" in d.aviso.text()
    d.c_modo.setCurrentIndex(0)
    d._a_donde = lambda: ""       # se arrepintió al elegir dónde guardar
    p.tocar(d.b_llevar)
    assert not d.trabajando
    d._a_donde = lambda: "C:/x/fiesta.djauto"
    p.tocar(d.b_llevar)
    assert d.trabajando and not d.b_traer.isEnabled() and p.v.resumen.startswith("Guardando canciones")
    assert esperar(lambda: d.linea.text() == "Listo: 3 canciones, 460 MB.") and "solo entre tus PC" in d.detalle.text() and not p.v.trabajo.isVisible()
    # Traer: entran sin parar la música
    p.empezar()
    d._de_donde = lambda: "C:/x/fiesta.djauto"
    p.tocar(d.b_traer)
    assert esperar(lambda: d.linea.text() == "Listo: entró 1 canción.") and "Otra: está dañado" in d.detalle.text()
    assert esperar(lambda: p.ordenes("recargar"), 6) and p.v.fase == "sonando"


def test_aprender_de_mezclas_de_djs(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.tocar(p.v.b_aprendio)
    assert esperar(lambda: any("33 cambios medidos" in q.text() for q in p.v.aprendido.findChildren(type(p.v.marca))))
    p.tocar(p.v.aprendido.b_maestros)
    d = p.v.maestros
    assert d.isVisible()
    d._cuales = lambda: []        # se arrepintió al elegir
    p.tocar(d.b_elegir)
    assert not d.trabajando
    d._cuales = lambda: ["C:/x/lenta.mp3", "C:/x/otra.mp3"]
    p.tocar(d.b_elegir)
    assert esperar(lambda: d.detalle.text() == "Mido los cambios: 7 de 21. Boda") and d.linea.text() == "Aprendiendo de DJs: 40 % (mezcla 1 de 2)" and p.v.trabajo.isVisible()
    p.tocar(d.b_parar)
    assert esperar(lambda: d.linea.text().startswith("Cancelado.")) and d.b_elegir.isEnabled()
    d._cuales = lambda: ["C:/x/sin ritmo.mp3"]
    p.tocar(d.b_elegir)
    assert esperar(lambda: d.linea.text() == "No pude leer esas mezclas.") and "sin ritmo.mp3" in d.detalle.text()
    d._cuales = lambda: ["C:/x/boda.mp3"]
    p.tocar(d.b_elegir)
    assert esperar(lambda: d.linea.text() == "Listo: medí 33 cambios.") and "En boda.mp3 no reconocí: 1:05 a 3:10." in d.detalle.text()


def test_un_trabajo_a_la_vez_y_se_puede_cancelar(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    d = p.v.otra_pc
    p.v._ver(d)
    d._a_donde = lambda: "C:/x/lento.djauto"
    p.tocar(d.b_llevar)
    assert esperar(lambda: "5,4 GB" in d.detalle.text())
    p.v.agregar.empezar()
    assert not p.v.agregar.trabajando and "guardando canciones" in p.v.agregar.linea.text()
    p.v.mejoras.instalar("songformer")
    assert not p.v.mejoras.trabajando and p.v.trabajo.isVisible()       # el aviso del que sí trabaja no se borra
    p.tocar(d.b_parar)
    assert esperar(lambda: d.linea.text().startswith("Cancelado.")) and d.b_llevar.isEnabled() and not p.v.trabajo.isVisible()
    # Si el proceso muere de golpe, se dice y se puede repetir enseguida
    d._a_donde = lambda: "C:/x/roto.djauto"
    p.tocar(d.b_llevar)
    assert esperar(lambda: "de golpe" in d.linea.text())
    d._a_donde = lambda: "C:/x/lento.djauto"
    p.tocar(d.b_llevar)
    assert d.trabajando and esperar(d.proceso.vivo)
    p.v.close()                   # cerrar cancela y no deja nada detrás
    assert esperar(lambda: not p.v._queda(), 10)


def test_hacer_un_edit(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.tocar(p.v.b_edit)
    d = p.v.edit
    assert not d.b_hacer.isEnabled() and "Elige al menos 2" in d.dichas.text() and d.c_ritmo.count() == 6
    QTest.keyClicks(d.buscar, "cancion numero 1")
    QTest.keyClick(d.buscar, Qt.Key.Key_Return)
    assert d.isVisible() and not d.trabajando and d.c_ritmo.count() == 6

    def boton(n):
        QTest.mouseClick(d.vista.viewport(), Qt.MouseButton.LeftButton, pos=d.fila._boton(d.vista.visualRect(d.modelo.index(n)), False).center())

    boton(0)
    boton(1)
    assert len(d.elegidas) == 2 and d.modelo.marcas == {k: "Elegida" for k in d.elegidas} and d.b_hacer.isEnabled()
    boton(1)
    assert len(d.elegidas) == 1 and not d.b_hacer.isEnabled()
    for c in d.modelo.visibles[1:8]:
        d.elegir(c)
    assert len(d.elegidas) == 6 and "Máximo 6" in d.dichas.text()
    p.tocar(d.b_ritmo)            # la última marcada pone el ritmo
    assert d.c_ritmo.currentText().startswith("El de Canción número")
    d.c_ritmo.setCurrentIndex(d.c_ritmo.findData("dembow"))
    p.tocar(d.b_hacer)
    assert esperar(lambda: d.linea.text() == "Listo: 1:52 sobre el ritmo de Rakata.")
    t = d.detalle.text()
    assert "Entraron: Dile, Ginza." in t and "No entró Rápida: va a otra velocidad y habría que estirarla demasiado." in t and "uno__s1.mp3" in t and "Escúchalo" in t
    p.tocar(d.b_hacer)            # lo mismo otra vez es otra versión
    assert esperar(lambda: "uno__s2.wav" in d.detalle.text()) and d.b_ver.isVisible()
    d.c_ritmo.setCurrentIndex(d.c_ritmo.findData("salsa"))
    p.tocar(d.b_hacer)
    assert esperar(lambda: d.linea.text().startswith("No alcanzan las canciones")) and "No entró Lenta: no pude seguir su ritmo" in d.detalle.text()


def test_mejoras_solo_empieza_con_el_boton(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.tocar(p.v.b_ajustes)
    p.tocar(p.v.ajustes.b_mejoras)
    d = p.v.mejoras
    assert esperar(lambda: d.estado) and not d.trabajando and not d.proceso.vivo()
    dicho = " ".join(q.text() for q in d.findChildren(type(d.linea)))
    assert "CC BY-NC 4.0" in dicho and "2,6 GB" in dicho and "1,8 GB" in dicho and "80 MB" in dicho
    assert [b.isVisible() for _, b in d.filas.values()] == [False, True, True]
    p.tocar(d.filas["songformer"][1])
    assert esperar(lambda: d.linea.text() == "Descargando: 1,0 GB de 2,5 GB") and p.v.resumen == "Descargando: 40 %"
    p.tocar(d.b_parar)
    assert esperar(lambda: "siguen donde quedaron" in d.linea.text())
    d.poner({"demucs": True, "songformer": True, "cuda": False, "tarjeta": None})
    assert not any(b.isVisible() for _, b in d.filas.values()) and "no hace falta" in d.filas["cuda"][0].text()


def test_la_cabecera_y_las_ventanas_nuevas_caben(armar):
    p = armar()
    assert esperar(lambda: p.v.fase == "listo")
    p.v._avance(p.v.agregar, "Preparando música: 12 de 40")
    for ancho, alto in ((1024, 680), (1280, 800)):
        for letra in (1.0, 1.3):
            p.v.agrandar(letra)
            p.v.resize(ancho, alto)
            QApplication.processEvents()
            assert (p.v.width(), p.v.height()) == (ancho, alto)
            rectos = [w.geometry() for w in (p.v.marca, *p.v.arriba) if w.isVisible()]
            assert len(rectos) >= 6 and not any(a.intersects(b) for i, a in enumerate(rectos) for b in rectos[i + 1:])
            for b in p.v.arriba:
                assert b.width() >= b.fontMetrics().horizontalAdvance(b.text()), b.text()
            assert "12 de 40" in p.v.trabajo.text() and p.v.trabajo.toolTip() == "Preparando música: 12 de 40"
            for d in p.v.trabajos:
                p.v._ver(d)
                pantalla = d.screen().availableGeometry().height()
                assert esperar(lambda: d.cuerpo.height() >= d.v.totalHeightForWidth(d.cuerpo.width()), 2), type(d).__name__
                assert d.cuerpo.width() <= d.width() and d.height() < pantalla and d.rect().contains(d.b_cerrar.geometry())      # lo que no cabe se desliza
                pide = lambda x: x.heightForWidth(x.width()) if x.hasHeightForWidth() else x.sizeHint().height()
                cortados = lambda: [x.text() for x in d.findChildren(type(d.linea)) if x.isVisible() and x.height() < pide(x)]
                assert esperar(lambda: not cortados(), 2), cortados()
                d.close()
