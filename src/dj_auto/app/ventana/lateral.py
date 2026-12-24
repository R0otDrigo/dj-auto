"""A la derecha: avisos, pedidos que esperan y lo que vendría después."""

from __future__ import annotations

import time

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.ficha import artista_titulo

TINTA_DE = {"advertencia": es.NARANJA, "error": es.CORAL, "aviso": es.ALTO}
DURAN_S = {"aviso": 9, "advertencia": 60, "error": 3600}


class Tarjeta(QFrame):
    cerrada = Signal(object)

    def __init__(self, tipo: str, texto: str):
        super().__init__()
        self.tipo, self.texto, self.nace = tipo, texto, time.monotonic()
        letra = es.PAPEL if tipo == "aviso" else es.NEGRO
        self.setStyleSheet(f"Tarjeta {{ background: {TINTA_DE[tipo]}; border-radius: 6px; }} QLabel {{ color: {letra}; }}"
                           f"QPushButton {{ background: transparent; border: 2px solid transparent; color: {letra}; padding: 0 6px; }}"
                           f"QPushButton:hover, QPushButton:focus {{ border-color: {letra}; background: transparent; }}")
        fuera, dentro = QHBoxLayout(self), QVBoxLayout()
        fuera.setContentsMargins(14, 10, 8, 11)
        dentro.setSpacing(1)
        if tipo != "aviso":
            cabeza = QLabel("Atención" if tipo == "advertencia" else "Hay un problema")
            cabeza.setStyleSheet("font-weight: 700;")
            dentro.addWidget(cabeza)
        cuerpo = QLabel(texto)
        cuerpo.setWordWrap(True)
        cuerpo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dentro.addWidget(cuerpo)
        quita = QPushButton("×")
        quita.setAccessibleName("Cerrar aviso")
        quita.setToolTip("Cerrar")
        quita.clicked.connect(lambda: self.cerrada.emit(self))
        fuera.addLayout(dentro, 1)
        fuera.addWidget(quita, 0, Qt.AlignmentFlag.AlignTop)
        self.setAccessibleName(texto)


class Avisos(QWidget):
    """Primero lo importante y luego lo más nuevo. Una advertencia se queda un minuto; un aviso simple, unos segundos."""

    def __init__(self):
        super().__init__()
        self.caben, self.tarjetas = 2, []
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        self.reloj = QTimer(self, interval=1000)
        self.reloj.timeout.connect(self._limpiar)
        self.hide()

    def poner(self, tipo: str, texto: str) -> None:
        for t in [t for t in self.tarjetas if t.texto == texto]:
            self.quitar(t)
        t = Tarjeta(tipo, texto)
        t.cerrada.connect(self.quitar)
        lugar = 0 if tipo != "aviso" else sum(x.tipo != "aviso" for x in self.tarjetas)
        self.tarjetas.insert(lugar, t)
        self.v.insertWidget(lugar, t)
        self.show()
        self.acomodar(self.caben)
        self.reloj.start()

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
        self.setVisible(bool(self.tarjetas))
        if not self.tarjetas:
            self.reloj.stop()

    def _limpiar(self) -> None:
        for t in list(self.tarjetas):
            if time.monotonic() - t.nace > DURAN_S[t.tipo]:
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
        v.addWidget(_corta(p["nombre"], fuerte=True))
        v.addWidget(_corta(que, True))
        b = es.marcar(QPushButton("Quitar"), plano=True)
        b.setAccessibleName(f"Quitar el pedido {p['nombre']}")
        b.clicked.connect(lambda _, n=p["n"]: self.quitar.emit(n))
        h.addLayout(v, 1)
        h.addWidget(b)
        return w

    def _futura(self, x: dict) -> QWidget:
        artista, titulo = artista_titulo(x["nombre"])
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
