"""Los mandos y la barra para calificar cada mezcla."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider, QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.textos import RITMOS, corto


class Mandos(QWidget):
    empezar, pausar, seguir, mezclar, parar = (Signal() for _ in range(5))
    volumen, ritmo = Signal(int), Signal(str)

    def __init__(self, ritmo: str, volumen: int):
        super().__init__()
        self.pausada = self.apurado = False
        self.b_empezar, self.b_pausa, self.b_mezclar, self.b_parar = (QPushButton(s) for s in ("Empezar", "Pausa", "Mezclar ya", "Parar"))
        es.marcar(self.b_empezar, principal=True)
        es.marcar(self.b_mezclar, principal=True)
        self.b_pausa.setToolTip("Pausa o sigue (Espacio)")
        self.b_mezclar.setToolTip("Cambia de canción en el próximo buen momento (Ctrl+M)")
        self.b_parar.setToolTip("Baja el volumen y termina")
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
        for b in (self.b_empezar, self.b_mezclar, self.b_pausa, self.b_parar):
            h.addWidget(b)
        h.addStretch(1)
        h.addLayout(tramos)
        h.addSpacing(14)
        h.addWidget(QLabel("Volumen"))
        h.addWidget(self.deslizador, 1)
        h.addWidget(self.cuanto)
        self.poner("cargando")

    def agrandar(self, escala: float) -> None:
        self.cuanto.setFixedWidth(round(34 * escala))

    def alternar(self) -> None:
        (self.seguir if self.pausada else self.pausar).emit()

    def _parar(self) -> None:
        """Un toque sin querer no debe apagar la fiesta: pide otro."""
        if self.duda.isActive():
            self.duda.stop()
            self.b_parar.setText("Parar")
            self.parar.emit()
        else:
            self.b_parar.setText("¿Parar? Toca otra vez")
            self.duda.start()

    def poner(self, fase: str, pausada: bool = False, apurado: bool = False) -> None:
        suena = fase == "sonando"
        self.pausada = pausada
        self.b_empezar.setVisible(not suena)
        self.b_empezar.setEnabled(fase == "listo")
        for b in (self.b_pausa, self.b_mezclar, self.b_parar):
            b.setVisible(suena)
        self.b_pausa.setText("Seguir" if pausada else "Pausa")
        self.b_mezclar.setText("Buscando..." if apurado else "Mezclar ya")
        self.b_mezclar.setEnabled(not apurado and not pausada)
        if not suena and self.duda.isActive():
            self.duda.stop()
            self.b_parar.setText("Parar")

    def elegir_ritmo(self, clave: str) -> None:
        for b in self.grupo.buttons():
            if b.clave == clave and not b.isChecked():
                b.setChecked(True)


class BarraVoto(QWidget):
    """Siempre ocupa lo mismo: al aparecer no mueve lo que alguien está por tocar."""

    votar = Signal(int, bool, str)

    def __init__(self, volver_ms: int):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.voto, self.puesto = None, None       # la mezcla por calificar y lo último que se eligió
        self.callados: set = set()                # las que no quiso calificar
        self.pregunta, self.comentario = QLabel(), QLineEdit()
        self.buena, self.mala, self.no = QPushButton("Buena"), QPushButton("Mala"), QPushButton("Ahora no")
        es.marcar(self.buena, buena=True)
        es.marcar(self.mala, mala=True)
        es.marcar(self.no, plano=True)
        self.buena.setToolTip("Me gustó la mezcla (Ctrl+1)")
        self.mala.setToolTip("No me gustó (Ctrl+2)")
        self.comentario.setPlaceholderText("Por qué (opcional)")
        self.comentario.setMaxLength(300)
        self.comentario.setAccessibleName("Comentario de la mezcla, opcional")
        self.pregunta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.pregunta.setWordWrap(True)
        self.buena.clicked.connect(lambda: self._votar(True))
        self.mala.clicked.connect(lambda: self._votar(False))
        self.no.clicked.connect(self._callar)
        self.comentario.returnPressed.connect(self._comentar)
        self.volver_ms, self.vuelta = volver_ms, QTimer(self, singleShot=True)
        self.vuelta.timeout.connect(self._descansar)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 5, 10, 5)
        h.setSpacing(10)
        h.addWidget(self.pregunta, 3)
        h.addWidget(self.comentario, 2)
        for b in (self.buena, self.mala, self.no):
            h.addWidget(b)
        self._descansar()

    def agrandar(self, escala: float) -> None:
        self.setFixedHeight(round(58 * escala))

    def _ver(self, activa: bool, comentario: bool) -> None:
        for b in (self.buena, self.mala, self.no):
            b.setVisible(activa)
        self.comentario.setVisible(comentario)
        self.setStyleSheet(f"BarraVoto {{ background: {es.ALTO if activa else es.PANEL}; border-left: 8px solid {es.AMARILLO if activa else es.PANEL}; }}")

    def _descansar(self) -> None:
        self.voto = None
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
        self.voto, self.puesto = voto, None
        self.comentario.clear()
        self.comentario.setPlaceholderText("Por qué (opcional)")
        a, b = corto(voto["a"]), corto(voto["b"])
        breve = lambda s: s if len(s) <= 26 else s[:25].rstrip() + "…"
        self.pregunta.setText(f"¿Te gustó el cambio de {breve(a)} a {breve(b)}?")
        self.pregunta.setToolTip(f"{a} → {b}")
        es.marcar(self.pregunta, tenue=False, seccion=True)
        self._ver(True, True)

    def _votar(self, buena: bool) -> None:
        if not self.voto:
            return
        self.votar.emit(self.voto["numero"], buena, self.comentario.text().strip())
        con = bool(self.comentario.text().strip())
        self.ultima = self.voto["numero"], buena
        self.puesto, self.voto = self.voto["numero"], None
        self._ver(False, not con)
        self.comentario.clear()
        self.comentario.setPlaceholderText("¿Quieres contar por qué? Escribe y pulsa Enter")
        self.pregunta.setText(f"Anotado: {'buena' if buena else 'mala'}. Ya lo uso para elegir la próxima mezcla.")
        self.vuelta.start(self.volver_ms)

    def _comentar(self) -> None:
        """Tras votar, el comentario repite el voto con la explicación. Antes de votar solo queda escrito."""
        if self.voto or not self.puesto or not self.comentario.text().strip():
            return
        self.votar.emit(*self.ultima, self.comentario.text().strip())
        self.comentario.hide()
        self.comentario.clear()
        self.pregunta.setText("Gracias, quedó anotado.")
        self.vuelta.start(3000)

    def _callar(self) -> None:
        if self.voto:
            self.callados.add((self.voto["numero"], self.voto["b"]))
        self._descansar()

    def olvidar(self) -> None:
        """Sesión nueva: los números de mezcla empiezan otra vez."""
        self.callados.clear()
        self.puesto = None
        self.vuelta.stop()
        self._descansar()
