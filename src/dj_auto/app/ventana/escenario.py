"""Lo que suena, en grande. Es un cartel de dos tintas: la canción de ahora y la que sigue.

Mientras se mezclan, la tinta de la que entra va cubriendo a la otra: se ve de lejos cuánto falta.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.textos import reloj, tecnica
from dj_auto.ficha import artista_titulo

REPOSO = 0.64     # parte del cartel para la canción que suena
CORTE = 26        # inclinación del borde entre las dos tintas


class Cartel(QWidget):
    def __init__(self):
        super().__init__()
        self.e, self.tintas, self.escala = {}, {}, 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def poner(self, estado: dict) -> None:
        self.e = estado
        c, p = estado.get("cancion") or {}, estado.get("proxima") or {}
        # Para quien usa lector de pantalla
        self.setAccessibleName(f"Suena {' - '.join(filter(None, artista_titulo(c.get('nombre', ''))))}"
                               + (f". Sigue {artista_titulo(p['nombre'])[1]} en {reloj(p['faltan'])}" if p else ""))
        self.update()

    def _tinta(self, c: dict | None) -> QColor:
        return QColor(self.tintas.get((c or {}).get("genero", ""), es.CREMA))

    def paintEvent(self, _) -> None:
        e, W, H = self.e, self.width(), self.height()
        d = QPainter(self)
        d.setRenderHint(QPainter.RenderHint.Antialiasing)
        d.fillRect(self.rect(), QColor(es.FONDO))
        if not e.get("cancion"):
            return
        borde = QPainterPath()
        borde.addRoundedRect(QRectF(0, 0, W, H), 8, 8)
        d.setClipPath(borde)
        mezcla, proxima = e.get("mezcla"), e.get("proxima")
        izquierda, derecha = (mezcla["de"], mezcla["a"]) if mezcla else (e["cancion"], proxima)
        avance = min(1.0, max(0.0, mezcla["avance"])) if mezcla else 0.0
        x = W * REPOSO * (1 - avance)
        # Al final del recorrido el borde inclinado también tiene que salir
        x -= CORTE * (1 - x / (W * REPOSO))
        dx = CORTE / 2
        lado_a = QPolygonF([QPointF(-CORTE, 0), QPointF(x + dx, 0), QPointF(x - dx, H), QPointF(-CORTE, H)])
        lado_b = QPolygonF([QPointF(x + dx, 0), QPointF(W, 0), QPointF(W, H), QPointF(x - dx, H)])
        tinta_a, tinta_b = self._tinta(izquierda), self._tinta(derecha) if derecha else QColor(es.PANEL)
        if tinta_a == tinta_b:   # mismo género: la que sigue empieza más clara y toma su color al entrar
            tinta_b = es.mezclar_tintas(es.PAPEL, tinta_b.name(), 0.42 + 0.58 * avance)
        for lado, c, tinta in ((lado_a, izquierda, tinta_a), (lado_b, derecha, tinta_b)):
            p = QPainterPath()
            p.addPolygon(lado)
            d.save()
            d.setClipPath(p, Qt.ClipOperation.IntersectClip)
            d.fillPath(p, tinta)
            if c is izquierda:
                self._ahora(d, QRectF(0, 0, W * REPOSO, H), c, e, bool(mezcla))
            else:
                self._sigue(d, QRectF(x + dx, 0, W - x - dx, H), c, e, mezcla)
            d.restore()
        d.setPen(QPen(QColor(es.FONDO), 7))
        d.drawLine(QPointF(x + dx, 0), QPointF(x - dx, H))
        if e.get("pausa"):
            d.fillRect(self.rect(), QColor(19, 18, 16, 150))
            f = es.cartel(round(min(H * 0.34, 84)))
            m = QFontMetricsF(f)
            caja = QRectF(0, 0, m.horizontalAdvance("En pausa") + 56, m.height() + 16)
            caja.moveCenter(QPointF(W / 2, H / 2))
            d.setPen(Qt.PenStyle.NoPen)
            d.setBrush(QColor(es.PAPEL))
            d.drawRoundedRect(caja, 8, 8)
            self._linea(d, caja, "En pausa", f, centro=True)

    def _linea(self, d, r: QRectF, s: str, f, color=es.NEGRO, centro=False, derecha=False) -> None:
        d.setFont(f)
        d.setPen(QColor(color))
        lado = Qt.AlignmentFlag.AlignHCenter if centro else Qt.AlignmentFlag.AlignRight if derecha else Qt.AlignmentFlag.AlignLeft
        d.drawText(r, lado | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine, s)

    def _titulo(self, d, r: QRectF, s: str, maximo: int, minimo: int) -> float:
        """Dibuja desde arriba y devuelve dónde termina."""
        f, lineas = es.encajar(s, int(r.width()), int(r.height()), maximo, minimo)
        y = r.top()
        for x in lineas:
            self._linea(d, QRectF(r.left(), y, r.width() + 4, f.pixelSize() * 1.02), x, f)
            y += f.pixelSize() * 1.02
        return y

    def _ahora(self, d, r: QRectF, c: dict, e: dict, mezclando: bool) -> None:
        k, margen = self.escala, 24
        artista, titulo = artista_titulo(c.get("nombre", ""))
        ancho, alto = r.width() - 2 * margen - CORTE / 2, r.height()
        f = es.texto(round(16 * k), True)
        arriba = 16 + 24 * k
        self._linea(d, QRectF(margen, 14, ancho, 24 * k), "Se va" if mezclando else "Suena ahora", f)
        genero = c.get("genero", "")
        if genero:
            m = QFontMetricsF(f)
            w = m.horizontalAdvance(genero) + 20
            caja = QRectF(margen + ancho - w, 13, w, 26 * k)
            d.setPen(Qt.PenStyle.NoPen)
            d.setBrush(QColor(es.NEGRO))
            d.drawRoundedRect(caja, 4, 4)
            self._linea(d, caja, genero, f, self._tinta(c).name(), centro=True)
        pie = 40 * k if not mezclando else 12      # avance y tiempos
        letra = es.texto(round(min(27, alto * 0.115) * k))
        de_artista = letra.pixelSize() * 1.35 if artista else 0
        y = self._titulo(d, QRectF(margen, arriba + 2, ancho, alto - arriba - pie - de_artista - 6), titulo, round(min(104, alto * 0.42)), round(26 * k))
        if artista:
            s = QFontMetricsF(letra).elidedText(artista, Qt.TextElideMode.ElideRight, ancho)
            self._linea(d, QRectF(margen, y + 2, ancho, de_artista), s, letra)
        if mezclando or not e.get("duracion"):
            return
        # Avance de la canción
        f = es.texto(round(17 * k), True)
        m, yb = QFontMetricsF(f), alto - 14 - 12 * k
        van, total = reloj(e.get("posicion", 0)), reloj(e["duracion"])
        w1, w2 = m.horizontalAdvance("00:00") + 8, m.horizontalAdvance(total) + 12
        self._linea(d, QRectF(margen, yb - 14 * k, w1, 28 * k), van, f)
        self._linea(d, QRectF(margen + ancho - w2, yb - 14 * k, w2, 28 * k), total, f, derecha=True)
        riel = QRectF(margen + w1, yb - 5, ancho - w1 - w2, 10)
        d.setPen(Qt.PenStyle.NoPen)
        d.setBrush(QColor(20, 17, 11, 60))
        d.drawRoundedRect(riel, 5, 5)
        d.setBrush(QColor(es.NEGRO))
        parte = min(1.0, max(0.0, e.get("posicion", 0) / e["duracion"]))
        d.drawRoundedRect(QRectF(riel.left(), riel.top(), max(10.0, riel.width() * parte), 10), 5, 5)

    def _sigue(self, d, r: QRectF, c: dict | None, e: dict, mezcla: dict | None) -> None:
        k, margen = self.escala, 24
        x, ancho, alto = r.left() + margen, max(40.0, r.width() - 2 * margen), r.height()
        f, chica = es.texto(round(16 * k), True), es.texto(round(15 * k))
        if not c:
            self._linea(d, QRectF(x, 14, ancho, 24 * k), "Después", f, es.TENUE)
            buscando = e.get("calculando")
            fuente, lineas = es.encajar("Buscando la mejor mezcla" if buscando else "Ya elijo la siguiente", int(ancho), int(alto - 90), round(34 * k), round(20 * k), 3)
            y = 16 + 26 * k
            for s in lineas:
                self._linea(d, QRectF(x, y, ancho, fuente.pixelSize() * 1.1), s, fuente, es.PAPEL)
                y += fuente.pixelSize() * 1.1
            return
        artista, titulo = artista_titulo(c.get("nombre", ""))
        y = 14 + 24 * k
        if mezcla:
            self._linea(d, QRectF(x, 14, ancho, 24 * k), "Entra mezclándose", f)
            maximo = round(min(104, alto * 0.42))
            y += 4
        else:
            self._linea(d, QRectF(x, 14, ancho, 24 * k), "Un pedido entra en" if c.get("pedido") else "Sigue en", f)
            grande = es.cartel(round(min(76, alto * 0.31)))
            self._linea(d, QRectF(x, y + 2, ancho, grande.pixelSize() * 1.02), reloj(c.get("faltan", 0)), grande)
            y += grande.pixelSize() * 1.02 + 4
            maximo = round(min(40, alto * 0.17) * k)
        como = tecnica((mezcla or c).get("tecnica", ""))
        # La explicación va abajo; con poco espacio, primero la canción
        m = QFontMetricsF(chica)
        partes, linea = [], ""
        for p in f"Cambio: {como}".split() if como else []:
            if m.horizontalAdvance(f"{linea} {p}") > ancho and linea:
                partes.append(linea)
                linea = p
            else:
                linea = f"{linea} {p}".strip()
        partes = (partes + [linea])[:2] if linea else []
        letra = es.texto(round(min(27, alto * 0.115) * k)) if mezcla else chica    # al entrar se ve igual de grande que la otra
        de_artista = (letra.pixelSize() * 1.35 if mezcla else 24 * k) if artista else 0
        while partes and y + 19 * k * 1.02 + de_artista + len(partes) * 20 * k + 14 > alto:
            partes.pop()
        if len(partes) == 1 and linea != partes[0]:
            partes = [m.elidedText(f"Cambio: {como}", Qt.TextElideMode.ElideRight, ancho)]
        pie = len(partes) * 20 * k + 12
        y = self._titulo(d, QRectF(x, y, ancho, max(20.0, alto - y - pie - de_artista - 4)), titulo, maximo, round(19 * k))
        if artista:
            s = QFontMetricsF(letra).elidedText(artista, Qt.TextElideMode.ElideRight, ancho)
            self._linea(d, QRectF(x, y, ancho, de_artista), s, letra)
        for n, s in enumerate(partes):
            self._linea(d, QRectF(x, alto - pie + n * 20 * k, ancho, 20 * k), s, chica)


class Mensaje(QWidget):
    """Lo que hay que hacer ahora, cuando no suena nada."""

    def __init__(self):
        super().__init__()
        self.setObjectName("fondo")
        self.titulo, self.detalle, self.boton, self.otro = QLabel(), QLabel(), QPushButton(), QPushButton()
        self.escala, self.que, self.puesto = 1.0, None, None
        for w in (self.titulo, self.detalle):
            w.setWordWrap(True)
        fila = QHBoxLayout()
        fila.setSpacing(10)
        fila.addWidget(self.boton)
        fila.addWidget(self.otro)
        fila.addStretch()
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 12, 26, 12)
        v.setSpacing(8)
        v.addStretch()
        v.addWidget(self.titulo)
        v.addWidget(self.detalle)
        v.addSpacing(6)
        v.addLayout(fila)
        v.addStretch()
        es.marcar(self.boton, principal=True)

    def poner(self, titulo: str, detalle: str = "", boton: str = "", otro: str = "", alerta: bool = False) -> None:
        self.que = titulo, detalle, boton, otro, alerta
        if self.puesto == (self.que, self.escala):   # llega varias veces por segundo
            return
        self.puesto = self.que, self.escala
        self.titulo.setText(titulo)
        self.titulo.setFont(es.cartel(round(46 * self.escala)))
        self.titulo.setStyleSheet(f"font-family: Bahnschrift; font-size: {round(44 * self.escala)}px; font-weight: 700; color: {es.NARANJA if alerta else es.PAPEL};")
        self.detalle.setText(detalle)
        self.detalle.setStyleSheet(f"font-size: {round(18 * self.escala)}px; color: {es.TENUE};")
        self.detalle.setVisible(bool(detalle))
        for b, s in ((self.boton, boton), (self.otro, otro)):
            b.setText(s)
            b.setVisible(bool(s))


class Escenario(QStackedWidget):
    def __init__(self):
        super().__init__()
        self.mensaje, self.cartel = Mensaje(), Cartel()
        self.addWidget(self.mensaje)
        self.addWidget(self.cartel)

    def agrandar(self, escala: float) -> None:
        self.mensaje.escala = self.cartel.escala = escala
        if self.mensaje.que:
            self.mensaje.poner(*self.mensaje.que)
        self.cartel.update()

    def avisar(self, *que, **como) -> None:
        self.mensaje.poner(*que, **como)
        self.setCurrentWidget(self.mensaje)

    def sonar(self, estado: dict) -> None:
        self.cartel.poner(estado)
        self.setCurrentWidget(self.cartel)
