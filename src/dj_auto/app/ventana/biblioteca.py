"""Géneros y canciones. La lista se dibuja a mano: solo cuesta lo que se ve, aunque haya miles."""

from __future__ import annotations

from collections import Counter

from PySide6.QtCore import QAbstractListModel, QEvent, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QPushButton, QStyle, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.textos import limpio, reloj
from dj_auto.ficha import plano

CANCION = Qt.ItemDataRole.UserRole
SUELTAS = "Sin género"
LADO = "Preparándose", "Suena ahora", "Entrando", "Empezar"      # lo más largo que va a la derecha de una canción


class Canciones(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.todas, self.visibles = [], []
        self.genero, self.busca = None, ""
        self.marcas: dict[str, str] = {}    # lo que se dice de una canción: suena, sigue, pedida
        self.sonando = False

    def cargar(self, canciones: list[dict]) -> None:
        self.todas = [c | {"plano": plano(f"{c['artista']} {c['titulo']} {c['nombre']} {c['genero']}")} for c in canciones]
        self.filtrar(self.genero, self.busca)

    def filtrar(self, genero: str | None, busca: str) -> None:
        """Al escribir se busca en todas: nadie recuerda en qué género quedó una canción."""
        self.genero, self.busca, palabras = genero, busca, plano(busca).split()
        self.beginResetModel()
        if palabras:
            self.visibles = [c for c in self.todas if all(p in c["plano"] for p in palabras)]
        else:
            self.visibles = [c for c in self.todas if genero is None or c["genero"] == genero]
        self.endResetModel()

    def marcar(self, marcas: dict[str, str], sonando: bool) -> None:
        if (marcas, sonando) != (self.marcas, self.sonando):
            self.marcas, self.sonando = marcas, sonando
            if self.visibles:
                self.dataChanged.emit(self.index(0), self.index(len(self.visibles) - 1))

    def rowCount(self, padre=QModelIndex()) -> int:
        return 0 if padre.isValid() else len(self.visibles)

    def data(self, i, rol=Qt.ItemDataRole.DisplayRole):
        if not i.isValid():
            return None
        c = self.visibles[i.row()]
        if rol == CANCION:
            return c
        if rol == Qt.ItemDataRole.ToolTipRole:
            return c["nombre"]
        if rol in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            marca = self.marcas.get(c["id"]) or ("" if c["lista"] else "Preparándose")
            return ", ".join(x for x in (c["titulo"], c["artista"], c["genero"], marca) if x)
        return None


class Fila(QStyledItemDelegate):
    pedida = Signal(dict)

    def __init__(self, vista):
        super().__init__(vista)
        self.escala, self.tintas, self.accion = 1.0, {}, None    # `accion`: lo que dice el botón, si no es pedir o empezar

    def sizeHint(self, opcion, i) -> QSize:
        return QSize(100, round(52 * self.escala))

    def _boton(self, r: QRect, sonando: bool) -> QRect:
        m = QFontMetricsF(es.texto(round(14 * self.escala), True))       # depende de la letra que haya en esta PC
        w, h = max(round(90 * self.escala), round(max(m.horizontalAdvance(s) for s in LADO)) + 12), round(34 * self.escala)
        return QRect(r.right() - w - 8, r.center().y() - h // 2, w, h)

    def _texto(self, i) -> str:
        """Lo que dice el lado derecho; vacío si va el botón."""
        c, m = i.data(CANCION), i.model()
        return m.marcas.get(c["id"], "") if c["lista"] else "Preparándose"

    def paint(self, d: QPainter, opcion, i) -> None:
        c, k, r = i.data(CANCION), self.escala, opcion.rect
        elegida = bool(opcion.state & QStyle.StateFlag.State_Selected)
        encima = bool(opcion.state & QStyle.StateFlag.State_MouseOver)
        d.save()
        d.setRenderHint(QPainter.RenderHint.Antialiasing)
        if elegida or encima:
            d.fillRect(r, QColor(es.ALTO if elegida else "#252320"))
        d.fillRect(QRect(r.left(), r.top() + 7, 5, r.height() - 14), QColor(self.tintas.get(c["genero"], es.CREMA)))
        marca, sonando = self._texto(i), i.model().sonando
        chica = es.texto(round(14 * k))
        m = QFontMetricsF(chica)
        if marca:
            derecha = self._boton(r, sonando)    # misma columna que el botón: los tiempos quedan alineados
            derecha = QRect(derecha.left(), r.top(), derecha.width(), r.height())
            d.setFont(es.texto(round(14 * k), True))
            d.setPen(QColor(es.TENUE if marca == "Preparándose" else es.PAPEL))
            d.drawText(derecha, Qt.AlignmentFlag.AlignCenter, marca)
        else:
            derecha = self._boton(r, sonando)
            d.setPen(QColor(es.LINEA if not elegida else es.PAPEL))
            d.setBrush(QColor(es.PAPEL) if elegida else QColor(es.PANEL))
            d.drawRoundedRect(derecha, 6, 6)
            d.setFont(es.texto(round(14 * k), True))
            d.setPen(QColor(es.NEGRO if elegida else es.PAPEL))
            d.drawText(derecha, Qt.AlignmentFlag.AlignCenter, self.accion or ("Pedir" if sonando else "Empezar"))
        x, tiempo = r.left() + 17, reloj(c["duracion"])
        w = round(m.horizontalAdvance("00:00")) + 14
        ancho = derecha.left() - x - w - 8
        d.setFont(chica)
        d.setPen(QColor(es.TENUE))
        d.drawText(QRect(derecha.left() - w - 6, r.top(), w, r.height()), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, tiempo)
        titulo = es.texto(round(17 * k), True)
        abajo = " · ".join(s for s in (c["artista"], c["genero"] if i.model().genero is None or i.model().busca else "") if s)
        alto = r.height() if not abajo else round(29 * k)
        d.setFont(titulo)
        d.setPen(QColor(es.PAPEL if c["lista"] else es.TENUE))
        d.drawText(QRect(x, r.top() + (3 if abajo else 0), ancho, alto), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetricsF(titulo).elidedText(limpio(c["titulo"]), Qt.TextElideMode.ElideRight, ancho))
        if abajo:
            d.setFont(chica)
            d.setPen(QColor(es.TENUE))
            d.drawText(QRect(x, r.top() + alto, ancho, r.height() - alto - 5), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       m.elidedText(abajo, Qt.TextElideMode.ElideRight, ancho))
        d.restore()

    def editorEvent(self, ev, modelo, opcion, i) -> bool:
        if ev.type() == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton and not self._texto(i) \
                and self._boton(opcion.rect, modelo.sonando).contains(ev.position().toPoint()):
            self.pedida.emit(i.data(CANCION))
            return True
        return False


class PanelBiblioteca(QWidget):
    pedir_cancion = Signal(dict)     # la ventana decide si es pedir o empezar
    pedir_genero = Signal(str)
    cambio = Signal()                # otra selección: cambia lo que haría Empezar

    def __init__(self):
        super().__init__()
        self.escala, self.tintas = 1.0, {}
        self.generos = QListWidget()
        self.generos.setAccessibleName("Géneros")
        self.generos.setResizeMode(QListView.ResizeMode.Adjust)     # si aparece la barra, las cuentas se corren
        self.generos.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.titulo, self.accion, self.buscar = QLabel(), QPushButton(), QLineEdit()
        es.marcar(self.titulo, seccion=True)
        self.buscar.setPlaceholderText("Buscar")
        self.buscar.setAccessibleName("Buscar canción o artista")
        self.buscar.setClearButtonEnabled(True)
        self.buscar.setToolTip("Busca por canción, artista o género (Ctrl+F)")
        self.modelo, self.vista = Canciones(), QListView()
        self.vista.setModel(self.modelo)
        self.fila = Fila(self.vista)
        self.vista.setItemDelegate(self.fila)
        self.vista.setUniformItemSizes(True)
        self.vista.setMouseTracking(True)
        self.vista.setAccessibleName("Canciones")
        self.vista.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.vista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.vacia = es.marcar(QLabel(), tenue=True)
        self.vacia.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vacia.setWordWrap(True)
        QVBoxLayout(self.vista.viewport()).addWidget(self.vacia)
        self.con_cancion = False      # hay una canción elegida: Empezar arriba diría su nombre y no el del género

        arriba = QHBoxLayout()
        arriba.setSpacing(10)
        arriba.addWidget(self.titulo, 1)
        arriba.addWidget(self.accion)
        arriba.addWidget(self.buscar, 1)
        lado = QVBoxLayout()
        lado.setSpacing(8)
        lado.addLayout(arriba)
        lado.addWidget(self.vista, 1)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        h.addWidget(self.generos)
        h.addLayout(lado, 1)

        self.generos.currentRowChanged.connect(self._filtrar)
        self.buscar.textChanged.connect(self._filtrar)
        self.buscar.returnPressed.connect(self._primera)
        self.fila.pedida.connect(self.pedir_cancion)
        self.vista.activated.connect(lambda i: self.fila._texto(i) or self.pedir_cancion.emit(i.data(CANCION)))
        self.vista.selectionModel().currentChanged.connect(lambda *_: self.cambio.emit())
        self.accion.clicked.connect(lambda: self.pedir_genero.emit(self.genero() or ""))
        self.agrandar(1.0)

    def agrandar(self, escala: float) -> None:
        self.escala = self.fila.escala = escala
        self._ancho_generos()
        self.buscar.setMinimumWidth(round(150 * escala))
        for n in range(self.generos.count()):
            self.generos.item(n).setSizeHint(QSize(10, round(40 * escala)))
        self.modelo.layoutChanged.emit()
        self.boton()

    def genero(self) -> str | None:
        i = self.generos.currentItem()
        return i.data(CANCION) if i else None

    def cancion(self) -> dict | None:
        i = self.vista.currentIndex()
        return i.data(CANCION) if i.isValid() else None

    def cargar(self, canciones: list[dict]) -> None:
        """Conserva lo elegido: puede llegar música nueva mientras alguien mira la lista."""
        antes, elegida, y = self.genero(), self.cancion(), self.vista.verticalScrollBar().value()
        primera = not self.modelo.todas
        cuenta = Counter(c["genero"] for c in canciones)
        self.tintas = es.repartir_tintas(cuenta)
        self.fila.tintas = self.tintas
        self.generos.blockSignals(True)
        self.generos.clear()
        for g, n in [(None, len(canciones)), *sorted(cuenta.items(), key=lambda x: plano(x[0]))]:
            i = QListWidgetItem()
            i.setData(CANCION, g)
            i.setSizeHint(QSize(10, round(40 * self.escala)))
            i.setData(Qt.ItemDataRole.AccessibleTextRole, f"{'Todas' if g is None else g or SUELTAS}, {n} canciones")
            self.generos.addItem(i)
            self.generos.setItemWidget(i, self._etiqueta("Todas" if g is None else g or SUELTAS, n, self.tintas.get(g, es.PAPEL)))
        # Al abrir queda elegido el género con más canciones, para poder empezar con un solo toque
        quiere = max((g for g in cuenta if g), key=cuenta.get, default=None) if primera else antes
        fila = next((n for n in range(self.generos.count()) if self.generos.item(n).data(CANCION) == quiere), 0)
        self.generos.setCurrentRow(fila)
        self.generos.blockSignals(False)
        self._ancho_generos()
        self.modelo.cargar(canciones)
        self._filtrar()
        if elegida:
            n = next((n for n, c in enumerate(self.modelo.visibles) if c["id"] == elegida["id"]), None)
            if n is not None:
                self.vista.setCurrentIndex(self.modelo.index(n))
        self.vista.verticalScrollBar().setValue(y)

    def _ancho_generos(self) -> None:
        """Tan ancho como el nombre más largo, hasta un límite. Lo que no quepa termina en puntos y se lee entero al pasar el mouse."""
        k, m = self.escala, QFontMetricsF(es.texto(round(15 * self.escala), True))
        filas = [w for n in range(self.generos.count()) if (w := self.generos.itemWidget(self.generos.item(n)))]
        nombres = [q for w in filas for q in w.findChildren(QLabel) if q.property("nombre")]
        resto = 64 + m.horizontalAdvance("0000")
        ancho = round(min(230 * k, max([172 * k] + [m.horizontalAdvance(q.property("nombre")) + resto + 6 for q in nombres])))
        self.generos.setFixedWidth(ancho)
        for q in nombres:
            q.setText(m.elidedText(q.property("nombre"), Qt.TextElideMode.ElideRight, ancho - resto))
        for n in range(self.generos.count()):
            i = self.generos.item(n)
            i.setToolTip(i.data(CANCION) or "")

    def _etiqueta(self, nombre: str, n: int, tinta: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(9)
        punto, texto, cuantas = QLabel(), QLabel(nombre), QLabel(str(n))
        punto.setFixedSize(12, 12)
        punto.setStyleSheet(f"background: {tinta}; border-radius: 3px;")
        texto.setStyleSheet("font-weight: 600;")
        texto.setProperty("nombre", nombre)
        es.marcar(cuantas, tenue=True)
        h.addWidget(punto)
        h.addWidget(texto, 1)
        h.addWidget(cuantas)
        w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        return w

    def _filtrar(self, *_) -> None:
        g, busca = self.genero(), self.buscar.text().strip()
        self.modelo.filtrar(g, busca)
        n = len(self.modelo.visibles)
        self.titulo.setText(f"{n} con \"{busca}\"" if busca else f"{'Todas' if g is None else g or SUELTAS} · {n}")
        self.vacia.setText("" if n else f"No hay ninguna canción con \"{busca}\"." if busca else "Todavía no hay canciones.")
        self.vacia.setVisible(not n)
        self.vista.scrollToTop()
        self.boton()
        self.cambio.emit()

    def boton(self) -> None:
        g, busca = self.genero(), self.buscar.text().strip()
        suena = self.modelo.sonando
        largo = f"Pedir {g}" if suena else f"Empezar con {g}"
        self.accion.setVisible(bool(g) and not busca and (suena or self.con_cancion))
        # Con poco ancho manda el buscador; el género elegido ya se ve a la izquierda
        sobra = self.width() - self.generos.width() - self.buscar.minimumWidth() - round(70 * self.escala)
        ancho = lambda s: self.accion.fontMetrics().horizontalAdvance(s)
        self.accion.setText(largo if ancho(largo) < sobra else "Pedir género" if suena else "Empezar")
        self.accion.setToolTip(largo)
        self.buscar.setPlaceholderText("Buscar canción o artista" if sobra > 330 * self.escala else "Buscar")
        self.titulo.setVisible(sobra - (ancho(self.accion.text()) if self.accion.isVisibleTo(self) else 0) > self.titulo.sizeHint().width())

    def marcar(self, marcas: dict[str, str], sonando: bool) -> None:
        antes = self.modelo.sonando
        self.modelo.marcar(marcas, sonando)
        if antes != sonando:
            self.boton()

    def _primera(self) -> None:
        """Enter en la búsqueda: si queda una sola, se pide; si hay varias, se pasa a la lista."""
        if len(self.modelo.visibles) == 1:
            if not self.fila._texto(self.modelo.index(0)):
                self.pedir_cancion.emit(self.modelo.visibles[0])
        elif self.modelo.visibles:
            self.vista.setCurrentIndex(self.modelo.index(0))
            self.vista.setFocus()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.boton()
