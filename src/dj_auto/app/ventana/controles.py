"""Los mandos y la barra para calificar cada mezcla."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QTimer, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider, QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.textos import RITMOS, corto


class Mandos(QWidget):
    empezar, entrenar, pausar, seguir, mezclar, repetir, parar = (Signal() for _ in range(7))
    volumen, ritmo = Signal(int), Signal(str)

    def __init__(self, ritmo: str, volumen: int):
        super().__init__()
        self.pausada = self.apurado = self.entrenando = False
        self.b_empezar, self.b_entrenar, self.b_pausa, self.b_mezclar, self.b_repetir, self.b_parar = (
            QPushButton(s) for s in ("Empezar", "Entrenar", "Pausa", "Mezclar ya", "Repetir", "Parar"))
        es.marcar(self.b_empezar, principal=True)
        es.marcar(self.b_mezclar, principal=True)
        self.b_entrenar.setToolTip("Suenan solo los cambios entre canciones, uno tras otro, para calificarlos rápido")
        self.b_pausa.setToolTip("Pausa o sigue (Espacio)")
        self.b_repetir.setToolTip("Escuchar esta mezcla otra vez")
        self.b_parar.setToolTip("Baja el volumen y termina")
        self.b_entrenar.clicked.connect(self.entrenar)
        self.b_repetir.clicked.connect(self.repetir)
        self.b_empezar.clicked.connect(self.empezar)
        self.b_pausa.clicked.connect(self.alternar)
        self.b_mezclar.clicked.connect(self.mezclar)
        self.b_parar.clicked.connect(self._parar)
        self.duda = QTimer(self, singleShot=True, interval=3500)
        self.duda.timeout.connect(lambda: self.b_parar.setText("Parar"))

        self.grupo, tramos = QButtonGroup(self), QHBoxLayout()
        tramos.setSpacing(0)
        for clave, (nombre, ayuda) in RITMOS.items():
            b = QPushButton(nombre)
            b.setCheckable(True)
            b.setToolTip(ayuda)
            b.setAccessibleName(f"Ritmo {nombre}. {ayuda}")
            b.setChecked(clave == ritmo)
            es.marcar(b, tramo=True)
            b.clicked.connect(lambda _, c=clave: self.ritmo.emit(c))
            b.clave = clave
            self.grupo.addButton(b)
            tramos.addWidget(b)

        self.deslizador, self.cuanto = QSlider(Qt.Orientation.Horizontal), QLabel(str(volumen))
        self.deslizador.setRange(0, 100)
        self.deslizador.setPageStep(10)
        self.deslizador.setValue(volumen)
        self.deslizador.setMinimumWidth(90)
        self.deslizador.setMaximumWidth(230)
        self.deslizador.setAccessibleName("Volumen")
        self.deslizador.setToolTip("Volumen (Ctrl+Arriba y Ctrl+Abajo)")
        self.deslizador.valueChanged.connect(lambda v: (self.cuanto.setText(str(v)), self.volumen.emit(v)))
        self.cuanto.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        for b in (self.b_empezar, self.b_entrenar, self.b_mezclar, self.b_repetir, self.b_pausa, self.b_parar):
            h.addWidget(b)
        h.addStretch(1)
        h.addLayout(tramos)
        h.addSpacing(14)
        h.addWidget(QLabel("Volumen"))
        h.addWidget(self.deslizador, 1)
        h.addWidget(self.cuanto)
        self.ayuda = None
        self.poner("cargando")

    def agrandar(self, escala: float) -> None:
        self.cuanto.setFixedWidth(round(34 * escala))

    def alternar(self) -> None:
        (self.seguir if self.pausada else self.pausar).emit()

    def _parar(self) -> None:
        """Un toque sin querer no debe apagar la fiesta: pide otro."""
        if self.duda.isActive() or self.entrenando:
            self.duda.stop()
            self.b_parar.setText("Parar")
            self.parar.emit()
        else:
            self.b_parar.setText("¿Parar? Toca otra vez")
            self.duda.start()

    def poner(self, fase: str, pausada: bool = False, apurado: bool = False) -> None:
        self.entrenando = fase == "entrenando"
        suena = fase == "sonando" or self.entrenando
        self.pausada = pausada
        for b in (self.b_empezar, self.b_entrenar):
            b.setVisible(not suena)
        self.b_empezar.setEnabled(fase == "listo")
        self.b_entrenar.setEnabled(fase == "listo")
        for b in (self.b_pausa, self.b_mezclar, self.b_parar):
            b.setVisible(suena)
        self.b_repetir.setVisible(self.entrenando)
        for b in self.grupo.buttons():
            b.setVisible(not self.entrenando)      # al entrenar no hay canciones enteras que acortar o alargar
        self.b_pausa.setText("Seguir" if pausada else "Pausa")
        self.b_mezclar.setText("Siguiente" if self.entrenando else "Buscando..." if apurado else "Mezclar ya")
        ayuda = "Pasa a otra mezcla sin calificar esta (Ctrl+M)" if self.entrenando else "Cambia de canción en el próximo buen momento (Ctrl+M)"
        if ayuda != self.ayuda:
            self.ayuda = ayuda
            self.b_mezclar.setToolTip(ayuda)
        self.b_mezclar.setEnabled(self.entrenando or not apurado and not pausada)
        if not suena and self.duda.isActive():
            self.duda.stop()
            self.b_parar.setText("Parar")

    def elegir_ritmo(self, clave: str) -> None:
        for b in self.grupo.buttons():
            if b.clave == clave and not b.isChecked():
                b.setChecked(True)


class BarraVoto(QWidget):
    """Siempre ocupa lo mismo: al aparecer no mueve lo que alguien está por tocar."""

    votar = Signal(int, bool, str, bool)       # número, buena, comentario y muy buena
    guardar, no_van, pasar = Signal(int), Signal(int), Signal()

    def __init__(self, volver_ms: int):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.voto, self.puesto = None, None       # la mezcla por calificar y lo último que se eligió
        self.callados: set = set()                # las que no quiso calificar
        self.con_comentario = False
        self.pregunta, self.comentario = QLabel(), QLineEdit()
        self.muy, self.buena, self.mala, self.pareja, self.guarda, self.no = (QPushButton(s) for s in ("Muy buena", "Buena", "Mala", "No van juntas", "Guardar", "Ahora no"))
        self.de_guardar = None                    # la mezcla que guardaría el botón
        self.de_pareja = None                     # la mezcla cuyas canciones separaría el botón
        es.marcar(self.muy, buena=True)
        es.marcar(self.buena, buena=True)
        es.marcar(self.mala, mala=True)
        es.marcar(self.pareja, mala=True)
        es.marcar(self.no, plano=True)
        self.buena.setToolTip("Me gustó la mezcla (Ctrl+1)")
        self.mala.setToolTip("No me gustó cómo las mezcló (Ctrl+2)")
        self.pareja.setToolTip("Estas dos canciones no combinan, con ningún efecto: no las juntes más (Ctrl+4)")
        self.muy.setToolTip("Me encantó: haz más así (Ctrl+3)")
        self.guarda.setToolTip("Repetir esta mezcla igual otras veces, y juntar más seguido estas dos canciones (Ctrl+G)")
        self.comentario.setPlaceholderText("Por qué (opcional)")
        self.comentario.setMaxLength(300)
        self.comentario.setAccessibleName("Comentario de la mezcla, opcional")
        self.pregunta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.pregunta.setWordWrap(True)
        self.pregunta.installEventFilter(self)
        self.muy.clicked.connect(lambda: self._votar(True, True))
        self.guarda.clicked.connect(self._guardar)
        self.buena.clicked.connect(lambda: self._votar(True))
        self.mala.clicked.connect(lambda: self._votar(False))
        self.pareja.clicked.connect(self._separar)
        self.no.clicked.connect(self._callar)
        self.comentario.returnPressed.connect(self._comentar)
        self.volver_ms, self.vuelta = volver_ms, QTimer(self, singleShot=True)
        self.vuelta.timeout.connect(self._descansar)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 5, 10, 5)
        h.setSpacing(10)
        h.addWidget(self.pregunta, 3)
        h.addWidget(self.comentario, 2)
        for b in (self.muy, self.buena, self.mala, self.pareja, self.guarda, self.no):
            h.addWidget(b)
        self._descansar()

    def agrandar(self, escala: float) -> None:
        self.setFixedHeight(round(58 * escala))

    def _ver(self, activa: bool, comentario: bool) -> None:
        for b in (self.muy, self.buena, self.mala, self.no):
            b.setVisible(activa)
        self.guarda.setVisible(not activa and self.de_guardar is not None)      # se ofrece después de votarla buena
        self.pareja.setVisible(self.de_pareja is not None and (activa or self.de_guardar is None))     # y esta, también después de una mala
        self.con_comentario = comentario
        self._acomodar()
        self.setStyleSheet(f"BarraVoto {{ background: {es.ALTO if activa else es.PANEL}; border-left: 8px solid {es.AMARILLO if activa else es.PANEL}; }}")

    def _acomodar(self) -> None:
        """Si no alcanza el ancho, la pregunta manda: el comentario se puede escribir igual después de votar."""
        botones = [b.sizeHint().width() for b in (self.muy, self.buena, self.mala, self.pareja, self.guarda, self.no) if not b.isHidden()]
        libre = self.width() - 26 - sum(botones) - 10 * (len(botones) + 1)
        cabe = not self.voto or bool(self.comentario.text()) or libre >= 24 * self.fontMetrics().averageCharWidth() * 5 / 3
        self.comentario.setVisible(self.con_comentario and cabe)

    def event(self, ev) -> bool:
        """El ancho de los botones también cambia con el tamaño de la letra."""
        if ev.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest) and self.con_comentario:
            self._acomodar()
        return super().event(ev)

    def _descansar(self) -> None:
        self.voto = self.de_guardar = self.de_pareja = None
        self._ver(False, False)
        self.comentario.clear()
        self.pregunta.setText("Después de cada mezcla te preguntaré si te gustó. Con eso aprendo.")
        es.marcar(self.pregunta, tenue=True, seccion=False)

    def preguntar(self, voto: dict | None) -> None:
        """`voto`: la última mezcla sin calificar, según el motor."""
        if not voto or (voto["numero"], voto["b"]) in self.callados or voto == self.voto:
            return
        if self.puesto == voto["numero"] and self.vuelta.isActive():
            return   # el motor todavía no se entera del voto recién dado
        self.vuelta.stop()
        self.voto, self.puesto, self.de_guardar, self.de_pareja = voto, None, voto["numero"], voto["numero"]
        self.guarda.setText("Guardar")
        self.guarda.setEnabled(True)
        self.comentario.clear()
        self.comentario.setPlaceholderText("Por qué (opcional)")
        self.pregunta.setToolTip(f"{corto(voto['a'])} → {corto(voto['b'])}")
        es.marcar(self.pregunta, tenue=False, seccion=True)
        self._ver(True, True)
        self._decir()

    def _decir(self) -> None:
        """La pregunta con los nombres tan largos como quepan. Enteros están en la ayuda."""
        q, (a, b) = self.pregunta, (corto(self.voto[k]) for k in "ab")
        for n in (26, 18, 12, 0):
            breve = lambda s: s if len(s) <= n else s[: n - 1].rstrip() + "…"
            q.setText(f"¿Te gustó de {breve(a)} a {breve(b)}?" if n else "¿Te gustó esta mezcla?")
            if q.heightForWidth(q.width()) <= q.height():
                break

    def eventFilter(self, quien, ev) -> bool:
        """El espacio de la pregunta cambia con la ventana, la letra y los botones que se ven."""
        if ev.type() in (QEvent.Type.Resize, QEvent.Type.FontChange) and self.voto:
            self._decir()
        return super().eventFilter(quien, ev)

    def _guardar(self) -> None:
        self.guardar.emit(self.de_guardar)
        self.guarda.setText("Guardada")
        self.guarda.setEnabled(False)

    def _separar(self) -> None:
        """Las dos canciones no combinan. Si la mezcla no tenía voto, el motor la cuenta como mala, pero sin culpar al efecto."""
        n = self.de_pareja
        if n is None:
            return
        texto = self.comentario.text().strip() if self.voto else ""
        self.no_van.emit(n)
        if texto:
            self.votar.emit(n, False, texto, False)
        self.ultima, self.puesto = (n, False, False), n
        self.voto = self.de_guardar = self.de_pareja = None
        self._ver(False, not texto)
        self.comentario.clear()
        self.comentario.setPlaceholderText("¿Quieres contar por qué? Escribe y pulsa Enter")
        self.pregunta.setText("Anotado: no van juntas. No las vuelvo a juntar, salvo que alguien lo pida.")
        self.vuelta.start(self.volver_ms)

    def _votar(self, buena: bool, muy: bool = False) -> None:
        if not self.voto:
            return
        self.votar.emit(self.voto["numero"], buena, self.comentario.text().strip(), muy)
        con = bool(self.comentario.text().strip())
        self.ultima = self.voto["numero"], buena, muy
        if not buena:
            self.de_guardar = None
        self.puesto, self.voto = self.voto["numero"], None
        self._ver(False, not con)
        self.comentario.clear()
        self.comentario.setPlaceholderText("¿Quieres contar por qué? Escribe y pulsa Enter")
        self.pregunta.setText(f"Anotado: {'muy buena' if muy else 'buena' if buena else 'mala'}. {'Guárdala si quieres que la repita igual.' if buena else 'Ya lo uso para elegir la próxima mezcla.'}")
        self.vuelta.start(self.volver_ms)

    def _comentar(self) -> None:
        """Tras votar, el comentario repite el voto con la explicación. Antes de votar solo queda escrito."""
        if self.voto or not self.puesto or not self.comentario.text().strip():
            return
        n, buena, muy = self.ultima
        self.votar.emit(n, buena, self.comentario.text().strip(), muy)
        self.comentario.hide()
        self.comentario.clear()
        self.pregunta.setText("Gracias, quedó anotado.")
        self.vuelta.start(3000)

    def _callar(self) -> None:
        if self.voto:
            self.callados.add((self.voto["numero"], self.voto["b"]))
            self.pasar.emit()
        self._descansar()

    def olvidar(self) -> None:
        """Sesión nueva: los números de mezcla empiezan otra vez."""
        self.callados.clear()
        self.puesto = None
        self.vuelta.stop()
        self._descansar()
