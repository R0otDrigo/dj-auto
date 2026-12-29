"""A la derecha: avisos, pedidos que esperan y lo que vendría después."""

from __future__ import annotations

import time

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.textos import entero, titulos

TINTA_DE = {"advertencia": es.NARANJA, "error": es.CORAL, "aviso": es.ALTO}
DURAN_S = {"aviso": 9, "advertencia": 60, "error": 3600}
ORDEN = "error", "pregunta", "advertencia", "aviso"      # de arriba hacia abajo


class Tarjeta(QFrame):
    cerrada = Signal(object)
    elegida = Signal(object, str, dict)     # esta tarjeta, la orden para el motor y sus datos

    def __init__(self, tipo: str, texto: str, opciones: list[tuple[str, str, dict]] = (), breve: str = "", escala: float = 1.0):
        super().__init__()
        self.escala = escala
        self.tipo, self.texto, self.breve, self.nace = tipo, texto, breve or texto, time.monotonic()
        self.puesto = ORDEN.index("pregunta" if opciones else tipo)
        self.pedido, self.vista = opciones[0][2]["n"] if opciones else 0, False    # `vista`: el pedido ya apareció en la lista
        self.botones: list[QPushButton] = []
        self.forma: tuple | None = None
        fuera, dice_v = QHBoxLayout(self), QVBoxLayout()
        self.dentro, self.fila = QBoxLayout(QBoxLayout.Direction.TopToBottom), QBoxLayout(QBoxLayout.Direction.TopToBottom)
        fuera.setContentsMargins(14, 10, 8, 11)
        dice_v.setSpacing(1)
        self.dentro.setSpacing(8)
        self.fila.setSpacing(4)
        if tipo != "aviso" and not opciones:
            cabeza = QLabel("Atención" if tipo == "advertencia" else "Hay un problema")
            cabeza.setProperty("cabeza", "true")
            dice_v.addWidget(cabeza)
        self.cuerpo = cuerpo = QLabel(texto)
        cuerpo.setWordWrap(True)
        cuerpo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dice_v.addWidget(cuerpo)
        self.dentro.addLayout(dice_v, 1)
        for k, (dice, orden, datos) in enumerate(opciones):
            b = QPushButton()
            b.setAccessibleName(dice)
            b.setToolTip(dice)
            b.setProperty("dice", dice)
            b.setProperty("opcion", "primera" if k == 0 else "otra")
            b.clicked.connect(lambda _, o=orden, d=datos: self.elegida.emit(self, o, d))
            self.fila.addWidget(b)
            self.botones.append(b)
        if opciones:
            self.dentro.addLayout(self.fila)
        quita = QPushButton("×")
        quita.setAccessibleName("Cerrar aviso")
        quita.setToolTip("Cerrar")
        quita.clicked.connect(lambda: self.cerrada.emit(self))
        fuera.addLayout(self.dentro, 1)
        fuera.addWidget(quita, 0, Qt.AlignmentFlag.AlignTop)
        self._formar(296)
        self.setAccessibleName(texto)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._formar(self.width())
        self._acortar()

    def _formar(self, ancho: int) -> None:
        """En la columna los botones van uno bajo otro. A lo ancho van en fila, y el color queda en el borde: en un evento no debe tapar todo."""
        forma = "columna" if ancho < 480 else "pisos" if ancho < 980 else "fila", self.escala
        if forma == self.forma:
            return
        self.forma, (cual, k), D = forma, forma, QBoxLayout.Direction
        self.dentro.setDirection(D.LeftToRight if cual == "fila" else D.TopToBottom)
        self.dentro.setSpacing(18 if cual == "fila" else 8)
        self.fila.setDirection(D.TopToBottom if cual == "columna" else D.LeftToRight)
        self.fila.setSpacing(4 if cual == "columna" else 8)
        for b in self.botones:     # en la columna el ancho lo manda ella, no el título
            b.setSizePolicy(QSizePolicy.Policy.Fixed if cual == "fila" else QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        tinta, claro = TINTA_DE[self.tipo], self.tipo == "aviso" or cual != "columna"
        letra, fondo = (es.PAPEL, es.ALTO) if claro else (es.NEGRO, tinta)
        lleno = (tinta if self.tipo != "aviso" else es.PAPEL, es.NEGRO) if claro else (es.NEGRO, es.PAPEL)
        raya = f"border-left: 8px solid {tinta}; border-top-left-radius: 0; border-bottom-left-radius: 0;" if claro and self.tipo != "aviso" else ""
        self.setStyleSheet(f"Tarjeta {{ background: {fondo}; border-radius: 6px; {raya} }} QLabel {{ color: {letra}; font-size: {round(15 * k)}px; }} QLabel[cabeza=\"true\"] {{ font-weight: 700; }}"
                           f"QPushButton {{ background: transparent; border: 2px solid transparent; color: {letra}; padding: 0 6px; font-size: {round(15 * k)}px; }}"
                           f"QPushButton[opcion] {{ border: 2px solid {es.TENUE if claro else es.NEGRO}; border-radius: 5px; padding: {round(3 * k)}px 8px; font-weight: 600; }}"
                           f"QPushButton[opcion=\"primera\"] {{ background: {lleno[0]}; color: {lleno[1]}; border-color: {lleno[0]}; }}"
                           f"QPushButton:hover, QPushButton:focus {{ border-color: {es.PAPEL if claro or self.botones else letra}; }}")

    def _acortar(self) -> None:
        for b in self.botones:     # un título largo se acorta: entero queda al pasar el mouse
            dice, m = b.property("dice"), b.fontMetrics()
            if self.forma[0] == "fila":
                b.setFixedWidth(min(round(m.horizontalAdvance(dice)) + 32, self.width() // 5))
            else:
                b.setMinimumWidth(0)
                b.setMaximumWidth(16777215)
            b.setText(m.elidedText(dice, Qt.TextElideMode.ElideRight, max(40, b.width() - 24)))

    def medir(self, ancho: int, alto: int) -> int:
        """Alto que ocupa. Una pregunta se dice más corta si no cabe: los botones tienen que verse enteros."""
        self.setMinimumHeight(0)
        self._formar(ancho)
        self._acortar()
        for texto in dict.fromkeys((self.texto, self.breve)):
            self.cuerpo.setText(texto)
            self.cuerpo.setToolTip(self.texto if texto != self.texto else "")
            self.layout().invalidate()
            quiere = self.layout().totalHeightForWidth(ancho)
            if quiere <= alto:
                break
        self.setMinimumHeight(min(quiere, alto))
        return quiere


class Avisos(QWidget):
    """Primero lo importante y luego lo más nuevo. Una advertencia se queda un minuto; un aviso simple, unos segundos.

    La que ofrece opciones para un pedido se queda mientras ese pedido espere.
    """

    elegir = Signal(str, dict)
    cambio = Signal()       # entró o salió una tarjeta: la columna se reparte otra vez

    def __init__(self):
        super().__init__()
        self.caben, self.tarjetas, self.escala = 2, [], 1.0
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        self.reloj = QTimer(self, interval=1000)
        self.reloj.timeout.connect(self._limpiar)
        self.hide()

    def poner(self, tipo: str, texto: str, opciones: list[tuple[str, str, dict]] = (), breve: str = "") -> None:
        t = Tarjeta(tipo, texto, opciones, breve, self.escala)
        for x in [x for x in self.tarjetas if x.texto == texto or t.pedido and x.pedido == t.pedido]:
            self.quitar(x)
        t.cerrada.connect(self.quitar)
        t.elegida.connect(self._elegir)
        lugar = sum(x.puesto < t.puesto for x in self.tarjetas)
        self.tarjetas.insert(lugar, t)
        self.v.insertWidget(lugar, t)
        self.show()
        self.acomodar(self.caben)
        self.reloj.start()
        self.cambio.emit()

    def repartir(self, alto: int, lista: int) -> bool:
        """Con una pregunta abierta, ella va primero. Devuelve si debajo todavía cabe la lista de pedidos, que pide `lista`."""
        if not any(t.pedido for t in self.tarjetas):
            return True
        for t in [t for t in self.tarjetas if t.tipo == "aviso"]:
            self.quitar(t)
        usado = 0
        for t in self.tarjetas:
            usado += t.medir(self.width(), alto - usado) + 8
        return usado + lista + 4 <= alto

    def agrandar(self, escala: float) -> None:
        """En vivo se leen de lejos, como los botones."""
        self.escala = escala
        for t in self.tarjetas:
            t.escala = escala
            t._formar(t.width())
            t._acortar()

    def _elegir(self, t: Tarjeta, orden: str, datos: dict) -> None:
        self.quitar(t)
        self.elegir.emit(orden, datos)

    def pedidos(self, quedan: set[int]) -> None:
        """Lo que se preguntó por un pedido que ya entró o se quitó deja de tener sentido."""
        for t in [t for t in self.tarjetas if t.pedido]:
            if t.pedido in quedan:
                t.vista = True
            elif t.vista:
                self.quitar(t)

    def acomodar(self, caben: int) -> None:
        """En una ventana baja solo cabe uno: así los pedidos siguen a la vista."""
        self.caben = caben
        while len(self.tarjetas) > caben:
            self.quitar(self.tarjetas[-1])

    def quitar(self, t: Tarjeta) -> None:
        if t in self.tarjetas:
            self.tarjetas.remove(t)
            self.v.removeWidget(t)
            t.hide()
            t.deleteLater()
            self.cambio.emit()
        self.setVisible(bool(self.tarjetas))
        if not self.tarjetas:
            self.reloj.stop()

    def _limpiar(self) -> None:
        for t in list(self.tarjetas):
            if not t.pedido and time.monotonic() - t.nace > DURAN_S[t.tipo]:
                self.quitar(t)


def _corta(texto: str, tenue: bool = False, fuerte: bool = False) -> QLabel:
    """Una línea que no obliga a ensanchar la columna."""
    q = QLabel(texto)
    q.setWordWrap(True)
    q.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    if fuerte:
        q.setStyleSheet("font-weight: 600;")
    return es.marcar(q, tenue=True) if tenue else q


class Cola(QWidget):
    quitar = Signal(int)

    def __init__(self):
        super().__init__()
        self.tintas, self.antes = {}, None
        self.caja = QWidget()
        self.v = QVBoxLayout(self.caja)
        self.v.setContentsMargins(0, 0, 6, 0)
        self.v.setSpacing(8)
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setFrameShape(QFrame.Shape.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        s.setWidget(self.caja)
        s.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        f = QVBoxLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        f.addWidget(s)
        self.poner([], [], False)

    def poner(self, pedidos: list[dict], ruta: list[dict], sonando: bool) -> None:
        """Se rehace solo si algo cambió: el estado llega cuatro veces por segundo."""
        ahora = [tuple(sorted(p.items())) for p in pedidos], [x["id"] for x in ruta], sonando, tuple(self.tintas.items())
        if ahora == self.antes:
            return
        self.antes = ahora
        while (i := self.v.takeAt(0)) is not None:
            if i.widget():
                i.widget().hide()
                i.widget().deleteLater()
        self.v.addWidget(es.marcar(QLabel(f"Pedidos · {len(pedidos)}" if pedidos else "Pedidos"), seccion=True))
        if not pedidos:
            self.v.addWidget(_corta("Toca Pedir en una canción o en un género. La mezclaré apenas se pueda." if sonando
                                    else "Cuando suene la música podrás pedir canciones o cambiar de género.", True))
        for p in pedidos:
            self.v.addWidget(self._pedido(p))
        if ruta:
            self.v.addSpacing(8)
            self.v.addWidget(es.marcar(QLabel("Después, si nadie pide"), seccion=True))
            for x in ruta:
                self.v.addWidget(self._futura(x))
        self.v.addStretch()

    def _pedido(self, p: dict) -> QWidget:
        w = QFrame()
        w.setStyleSheet(f"QFrame {{ background: {es.PANEL}; border-radius: 6px; }}")
        h, v = QHBoxLayout(w), QVBoxLayout()
        h.setContentsMargins(12, 8, 6, 8)
        v.setSpacing(0)
        que = {"listo": "Lista para entrar", "buscando": "Buscando cómo mezclarla"}.get(p["estado"], "Esperando su turno")
        if p["estado"] == "espera" and p["intentos"]:
            que = "No combinó con la que suena. Va con la próxima"
        if p.get("igual") and p["estado"] != "listo":
            que = "La pondré aunque no combine"
        v.addWidget(_corta(entero(p["nombre"]), fuerte=True))
        v.addWidget(_corta(que, True))
        b = es.marcar(QPushButton("Quitar"), plano=True)
        b.setAccessibleName(f"Quitar el pedido {p['nombre']}")
        b.clicked.connect(lambda _, n=p["n"]: self.quitar.emit(n))
        h.addLayout(v, 1)
        h.addWidget(b)
        return w

    def _futura(self, x: dict) -> QWidget:
        artista, titulo = titulos(x["nombre"])
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(2, 0, 0, 0)
        h.setSpacing(10)
        punto = QLabel()
        punto.setFixedSize(12, 12)
        punto.setStyleSheet(f"background: {self.tintas.get(x.get('genero'), es.CREMA)}; border-radius: 3px;")
        h.addWidget(punto)
        h.addWidget(_corta(titulo + (f" · {artista}" if artista else "")), 1)
        return w
