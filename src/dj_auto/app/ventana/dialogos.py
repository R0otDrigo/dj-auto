"""Ventanas pequeñas: agregar música, lo que aprendió y ajustes. Ninguna detiene la música ni bloquea la principal."""

from __future__ import annotations

import os

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from dj_auto import ajustes
from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.proceso import Proceso, modulo
from dj_auto.app.ventana.textos import PERFILES, corto, cuanto, tecnica

ETAPAS = {"ritmo": "Escuchando su ritmo", "capas": "Separando voz e instrumentos", "lista": "Lista", "coros": "Buscando los coros de las nuevas"}


def _parrafo(s: str = "", tenue: bool = True) -> QLabel:
    q = QLabel(s or "\u00a0")       # vacío mide un punto menos y todo se corre al aparecer el texto
    q.setWordWrap(True)
    return es.marcar(q, tenue=tenue)


def _seccion(s: str) -> QLabel:
    return es.marcar(QLabel(s), seccion=True)


class Dialogo(QDialog):
    ocupado = staticmethod(lambda quien: "")     # la ventana dice aquí si hay otro trabajo largo en marcha

    def __init__(self, padre, titulo: str, ancho: int = 560):
        super().__init__(padre)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(ancho)
        self.ancho = ancho
        self.cuerpo, area, self.fuera = QWidget(), QScrollArea(), QVBoxLayout(self)
        self.v = QVBoxLayout(self.cuerpo)
        self.v.setContentsMargins(24, 20, 24, 12)
        self.v.setSpacing(12)
        self.fuera.setContentsMargins(0, 0, 0, 0)
        self.fuera.setSpacing(0)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        area.setWidget(self.cuerpo)
        self.fuera.addWidget(area, 1)
        self.bajo = 0        # alto mínimo propio
        self.cuerpo.installEventFilter(self)

    def eventFilter(self, quien, ev) -> bool:
        if quien is self.cuerpo and ev.type() == QEvent.Type.LayoutRequest:
            self._ajustar()
        return super().eventFilter(quien, ev)

    def event(self, ev) -> bool:
        listo = super().event(ev)
        if ev.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._ajustar()
        return listo

    def _ajustar(self) -> None:
        """El tamaño sigue al texto. Si no cabe en la pantalla, se desliza y los botones de abajo quedan a la vista."""
        pie = self.fuera.itemAt(1)
        self.setMinimumWidth(max(self.ancho, self.v.minimumSize().width() + 16))    # 16: por si aparece la barra
        alto = max(self.bajo, self.v.totalHeightForWidth(self.width()) + (pie.sizeHint().height() if pie else 0))
        alto = min(alto, self.screen().availableGeometry().height() - 48)    # el borde de la ventana también ocupa
        if alto != self.minimumHeight():
            self.setMinimumHeight(alto)
            self.resize(self.width(), alto)

    def pie(self, *antes: QWidget) -> None:
        h = QHBoxLayout()
        h.setContentsMargins(24, 6, 24, 20)
        for w in antes:
            h.addWidget(w)
        h.addStretch()
        self.b_cerrar = QPushButton("Cerrar")
        self.b_cerrar.clicked.connect(self.close)
        h.addWidget(self.b_cerrar)
        self.fuera.addLayout(h)


class Agregar(Dialogo):
    """Prepara música en otro proceso. Se puede cerrar esta ventana: el trabajo sigue."""

    nuevas = Signal()               # hay canciones listas que mostrar
    avance = Signal(str)            # resumen corto para la ventana principal; vacío si no hay trabajo

    def __init__(self, padre, orden: list[str] | None = None):
        super().__init__(padre, "Agregar música", 600)
        self.orden = orden or modulo("dj_auto.app.agregar")
        self.proceso = Proceso(self.orden, "agregar", self)
        self.proceso.suceso.connect(self.al_suceso)
        self.proceso.murio.connect(lambda _: self._descansar("La preparación se detuvo de golpe. Lo que ya estaba listo se conserva. Puedes intentarlo otra vez.")
                                   if self.trabajando else None)
        self.trabajando = self.repetir = False
        self.que = "Preparando música"
        self.v.addWidget(_parrafo("Elige una carpeta o canciones de esta PC. Las preparo una por una y puedes tocar las que ya estén, sin esperar al resto. "
                                  "Tus archivos no se mueven, no se copian y no cambian.", False))
        self.genero = QLineEdit()
        self.genero.setPlaceholderText("Vacío: uso el nombre de la carpeta")
        f = QFormLayout()
        f.addRow("Género", self.genero)
        self.c_primero, self.c_cuantas = QComboBox(), QComboBox()
        self.c_primero.setToolTip("Puedes cambiarlo mientras trabajo")
        self._generos([])
        for dice, n in (("Todas", 0), ("10 canciones", 10), ("25 canciones", 25), ("50 canciones", 50)):
            self.c_cuantas.addItem(dice, n)
        self.c_primero.activated.connect(lambda _: self.proceso.enviar("primero", genero=self.c_primero.currentData()))
        self.c_cuantas.activated.connect(lambda _: self.proceso.enviar("cuantas", n=self.c_cuantas.currentData()))
        f.addRow("Preparar primero", self.c_primero)
        f.addRow("Cuántas ahora", self.c_cuantas)
        self.v.addLayout(f)
        self.b_carpeta, self.b_canciones, self.b_revisar = QPushButton("Elegir carpeta"), QPushButton("Elegir canciones"), QPushButton("Buscar nuevas")
        es.marcar(self.b_carpeta, principal=True)
        self.b_revisar.setToolTip("Revisa las carpetas que ya agregaste")
        h = QHBoxLayout()
        for b in (self.b_carpeta, self.b_canciones, self.b_revisar):
            h.addWidget(b)
        h.addStretch()
        self.v.addLayout(h)
        self.b_carpeta.clicked.connect(self._carpeta)
        self.b_canciones.clicked.connect(self._canciones)
        self.b_revisar.clicked.connect(self.empezar)

        self.barra, self.linea, self.detalle, self.b_parar = QProgressBar(), _parrafo("", False), _parrafo(), QPushButton("Detener")
        self.barra.setTextVisible(False)
        self.v.addWidget(self.linea)
        self.v.addWidget(self.barra)
        self.v.addWidget(self.detalle)
        self.v.addWidget(_seccion("Carpetas agregadas"))
        self.lista = QVBoxLayout()
        self.lista.setSpacing(4)
        self.v.addLayout(self.lista)
        self.v.addStretch()
        self.b_parar.clicked.connect(self.detener)
        self.pie(self.b_parar)
        self._descansar("")
        self._fuentes()

    def _generos(self, hay: list[dict]) -> None:
        antes = self.c_primero.currentData() or ""
        self.c_primero.clear()
        self.c_primero.addItem("Un poco de cada género", "")
        for x in hay:
            if x["faltan"] and x["genero"]:
                self.c_primero.addItem(f"{x['genero']} (faltan {x['faltan']})", x["genero"])
        self.c_primero.setCurrentIndex(max(0, self.c_primero.findData(antes)))

    def _fuentes(self) -> None:
        while (i := self.lista.takeAt(0)) is not None:
            if i.widget():
                i.widget().hide()
                i.widget().deleteLater()
        fuentes = ajustes.leer()["fuentes"]
        if not fuentes:
            self.lista.addWidget(_parrafo("Ninguna todavía. También se usa la carpeta musica del programa."))
        for f in fuentes[:6]:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            q = QLabel(q_texto := f["ruta"] + (f"  ({f['genero']})" if f["genero"] else ""))
            q.setToolTip(q_texto)
            q.setMinimumWidth(60)
            b = es.marcar(QPushButton("Olvidar"), plano=True)
            b.setToolTip("Saca sus canciones de la lista. Los archivos no se borran")
            b.clicked.connect(lambda _, r=f["ruta"]: self._olvidar(r))
            h.addWidget(q, 1)
            h.addWidget(b)
            self.lista.addWidget(w)
        if len(fuentes) > 6:
            self.lista.addWidget(_parrafo(f"Y {len(fuentes) - 6} más."))

    def _olvidar(self, ruta: str) -> None:
        ajustes.guardar(fuentes=[f for f in ajustes.leer()["fuentes"] if f["ruta"] != ruta])
        self._fuentes()
        self.nuevas.emit()

    def _carpeta(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Elige una carpeta con música")
        if d:
            self.agregar([d])

    def _canciones(self) -> None:
        rutas, _ = QFileDialog.getOpenFileNames(self, "Elige canciones", "", "Música (*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.opus *.wma *.aiff *.aif)")
        if rutas:
            self.agregar(rutas)

    def agregar(self, rutas: list[str]) -> None:
        ajustes.agregar_fuentes(rutas, self.genero.text())
        self.genero.clear()
        self._fuentes()
        self.empezar()

    def empezar(self) -> None:
        if self.trabajando:   # se vuelve a revisar al terminar: ahí entra lo recién elegido
            self.repetir = True
            self.detalle.setText("Lo nuevo entra apenas termine lo que está en marcha.")
            return
        if otro := self.ocupado(self):
            self._descansar(f"Primero termino otra cosa: {otro}. Después toca Buscar nuevas.")
            return
        self.trabajando = True
        self.linea.setText("Revisando las canciones...")
        self.detalle.setText("")
        self.barra.setRange(0, 0)
        for w in (self.barra, self.b_parar):
            w.show()
        self.avance.emit("Revisando música")
        self.proceso.orden = [*self.orden, "--primero", self.c_primero.currentData(), "--cuantas", str(self.c_cuantas.currentData())]
        self.proceso.abrir()

    def detener(self) -> None:
        self.trabajando = self.repetir = False
        self.proceso.matar()
        self._descansar("Detenido. Lo que ya estaba listo se conserva.")
        self.nuevas.emit()

    def _descansar(self, texto: str) -> None:
        self.trabajando = False
        self.linea.setText(texto)
        self.barra.hide()
        self.b_parar.hide()
        self.avance.emit("")

    def al_suceso(self, x: dict) -> None:
        if x["evento"] == "revisando":
            self.barra.setRange(0, x["total"])
            self.barra.setValue(x["n"])
        elif x["evento"] == "hay":
            self._generos(x["generos"])
        elif x["evento"] == "espera":
            self.detalle.setText("Espero a que la PC tenga más memoria libre. La música no se afecta.")
        elif x["evento"] == "progreso":
            self.barra.setRange(0, x["total"])
            self.barra.setValue(x["hechas"])
            falta = f" Falta{'n' if not x['faltan_s'] or x['faltan_s'] >= 90 else ''} {cuanto(x['faltan_s'])}." if x["faltan_s"] else ""
            self.linea.setText(f"{x['hechas']} de {x['total']} listas.{falta}")
            self.detalle.setText(f"{ETAPAS[x['etapa']]}{': ' + corto(x['cancion']) if x['cancion'] else ''}")
            self.avance.emit(f"Preparando música: {x['hechas']} de {x['total']}")
            if x["etapa"] == "lista":
                self.nuevas.emit()
        elif x["evento"] == "fin":
            errores = x.get("errores", [])
            if x["motivo"] == "memoria":
                t = "Paré para no trabar la PC: quedaba muy poca memoria. Lo que ya estaba listo se conserva. Cierra otros programas e intenta de nuevo."
            elif x["motivo"] == "error":
                t = "No se pudo terminar. El detalle quedó en registros/agregar.log."
            elif x.get("nuevas"):
                t = f"Listo: {x['nuevas']} {'canción nueva' if x['nuevas'] == 1 else 'canciones nuevas'} para mezclar."
                if x.get("faltan"):
                    t += f" Falta{'n' if x['faltan'] > 1 else ''} {x['faltan']}: toca Buscar nuevas para seguir."
            else:
                t = "No encontré canciones nuevas." if not errores else "Ninguna de las nuevas se pudo preparar."
            self._descansar(t)
            self.detalle.setText("\n".join([f"{len(errores)} no se pudieron usar:"] + [f"{e['cancion']}: {e['texto']}" for e in errores[:5]]) if errores else "")
            self.nuevas.emit()
            if self.repetir:
                self.repetir = False
                self.proceso.termino.connect(self.empezar, Qt.ConnectionType.SingleShotConnection)


class Barra(QWidget):
    """Una técnica: cuántas gustaron de las que votaste."""

    def __init__(self, nombre: str, buenas: int, total: int):
        super().__init__()
        v, h = QVBoxLayout(self), QHBoxLayout()
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        t = tecnica(nombre)
        q = QLabel(t[:1].upper() + t[1:])
        q.setWordWrap(True)
        h.addWidget(q, 1)
        h.addWidget(es.marcar(QLabel(f"{buenas} de {total}"), tenue=True))
        p = QProgressBar()
        p.setTextVisible(False)
        p.setRange(0, max(1, total))
        p.setValue(buenas)
        v.addLayout(h)
        v.addWidget(p)


class Aprendido(Dialogo):
    olvidar = Signal(str)
    si_van = Signal(list)
    maestros = Signal()

    def __init__(self, padre):
        super().__init__(padre, "Lo que aprendió", 580)
        self.bajo = 480
        self.frase = _parrafo("Leyendo tus votos...", False)
        self.v.addWidget(self.frase)
        self.datos, self.guardadas, self.parejas = None, [], []
        self.caja, area = QWidget(), QScrollArea()
        self.dentro = QVBoxLayout(self.caja)
        self.dentro.setContentsMargins(0, 0, 10, 0)
        self.dentro.setSpacing(12)
        area.setWidgetResizable(True)
        area.setWidget(self.caja)
        self.v.addWidget(area, 1)
        self.b_maestros = QPushButton("Aprender de mezclas de DJs")
        self.b_maestros.clicked.connect(self.maestros)
        self.pie(self.b_maestros)

    def poner_guardadas(self, lista: list[dict]) -> None:
        self.guardadas = lista
        if self.datos:
            self.poner(self.datos)

    def poner_parejas(self, lista: list[dict]) -> None:
        self.parejas = lista
        if self.datos:
            self.poner(self.datos)

    def _fila(self, g: dict, une: str, ayuda: str, al_quitar) -> None:
        """Dos canciones y un botón para deshacer lo que la persona dijo de ellas."""
        fila, w = QHBoxLayout(), QWidget()
        fila.setContentsMargins(0, 0, 0, 0)
        texto, b = _parrafo(f"{corto(g['a'])} {une} {corto(g['b'])}", False), es.marcar(QPushButton("Quitar"), plano=True)
        texto.setToolTip(f"{g['a']} {une} {g['b']}")
        b.setAccessibleName(ayuda)
        b.clicked.connect(lambda _: al_quitar())
        fila.addWidget(texto, 1)
        fila.addWidget(b)
        w.setLayout(fila)
        self.dentro.addWidget(w)

    def _parejas(self) -> None:
        """Quitar una de aquí solo deja que vuelvan a sonar juntas."""
        self.dentro.addWidget(_seccion("Canciones que no van juntas"))
        if not self.parejas:
            return self.dentro.addWidget(_parrafo("Ninguna todavía. Si dos canciones no combinan, toca No van juntas después de oírlas: no las vuelvo a juntar y no culpo al efecto."))
        for g in self.parejas:
            self._fila(g, "y", f"Permitir otra vez {corto(g['a'])} con {corto(g['b'])}", lambda ids=g["ids"]: self.si_van.emit(ids))

    def _guardadas(self) -> None:
        """Las que se repiten igual. Quitarla borra solo la mezcla: las canciones no se tocan."""
        self.dentro.addWidget(_seccion("Mezclas guardadas"))
        if not self.guardadas:
            return self.dentro.addWidget(_parrafo("Ninguna todavía. Toca Guardar después de una mezcla que te encante: la repetiré igual y juntaré más seguido esas dos canciones."))
        for g in self.guardadas:
            self._fila(g, "→", f"Quitar la mezcla de {corto(g['a'])} a {corto(g['b'])}", lambda c=g["clave"]: self.olvidar.emit(c))

    def _maestros(self) -> None:
        self.dentro.addWidget(_seccion("De mezclas de DJs"))
        self.dentro.addWidget(_parrafo((self.datos.get("maestros") or "Todavía no leí ninguna mezcla de DJ.").replace("\n", " "), False))

    def poner(self, x: dict) -> None:
        self.datos = x
        while (i := self.dentro.takeAt(0)) is not None:
            if i.widget():
                i.widget().hide()
                i.widget().deleteLater()
        if not x["votos"]:
            self.frase.setText("Todavía no calificaste ninguna mezcla. Después de cada cambio toca Buena o Mala: con eso elige mejor la próxima.")
            self._guardadas()
            self._parejas()
            self._maestros()
            return self.dentro.addStretch()
        base = x.get("de_base", 0)
        self.frase.setText(f"Calificaste {x['votos'] - base} mezclas, que se suman a las {base} que venían con el programa. En total gustaron {x['buenas']}." if base else
                           f"Calificaste {x['votos']} mezclas: {x['buenas']} te gustaron.")
        self._guardadas()
        self._parejas()
        self.dentro.addWidget(_seccion("Tipos de mezcla que más te gustan"))
        for t in x["tecnicas"]:
            self.dentro.addWidget(Barra(t["nombre"], t["buenas"], t["total"]))
        if x.get("generos"):
            self.dentro.addWidget(_seccion("Géneros que no te gustó juntar"))
            for g in x["generos"]:
                self.dentro.addWidget(_parrafo(f"{g['a']} con {g['b']}: {g['buenas']} buenas de {g['total']}. Evito juntarlos, salvo que alguien lo pida.", False))
        self._maestros()
        self.dentro.addWidget(_seccion("Cómo lo usa"))
        self.dentro.addWidget(_parrafo("Prueba más seguido los tipos que te gustan, y de vez en cuando los otros por si cambias de idea.", False))
        if x["recetas_buenas"] or x["recetas_malas"]:
            self.dentro.addWidget(_parrafo(f"Las mezclas inventadas nuevas se parecen a las {x['recetas_buenas']} que te gustaron y se alejan de las {x['recetas_malas']} que no.", False))
        if x["influencia"] and x.get("acierto") is not None:
            t = (f"También adivina si una mezcla te va a gustar. En {x['probados']} votos que no conocía acertó {x['acierto']:.0%}; "
                 f"guiándose solo por el tipo de mezcla, {x['acierto_simple']:.0%}. Por eso le hace caso en parte ({x['influencia']:.0%}).")
        else:
            t = "También intenta adivinar si una mezcla te va a gustar, pero todavía no acierta lo suficiente y no lo usa. Con más votos puede mejorar."
        self.dentro.addWidget(_parrafo(t, False))
        self.dentro.addStretch()


class Ajustes(Dialogo):
    aparato = Signal(object)
    perfil = Signal(str)
    letra = Signal(float)
    revisar = Signal()
    mejoras = Signal()

    def __init__(self, padre):
        super().__init__(padre, "Ajustes", 560)
        a = ajustes.leer()
        self.c_aparato, self.c_perfil, self.c_letra = QComboBox(), QComboBox(), QComboBox()
        self.b_revisar = QPushButton("Actualizar lista")
        self.b_revisar.clicked.connect(self.revisar)
        self.elegido = a["salida"]
        self.poner_aparatos([], self.elegido)
        for k, nombre in PERFILES.items():
            self.c_perfil.addItem(nombre, k)
        self.c_perfil.setCurrentIndex(max(0, self.c_perfil.findData(a["perfil"])))
        for k, nombre in ((1.0, "Normal"), (1.15, "Grande"), (1.3, "Muy grande")):
            self.c_letra.addItem(nombre, k)
        self.poner_letra(a["texto"])
        self.v.addWidget(_seccion("Por dónde suena"))
        h = QHBoxLayout()
        h.addWidget(self.c_aparato, 1)
        h.addWidget(self.b_revisar)
        self.v.addLayout(h)
        self.v.addWidget(_parrafo("Si cambias mientras suena, la música hace una pausa muy corta."))
        self.v.addWidget(_seccion("Fuerza de esta PC"))
        self.v.addWidget(self.c_perfil)
        self.motor = _parrafo("Automático mira tu PC y elige. Básico no usa la tarjeta de video y deja libres más núcleos. Con música sonando, el cambio espera a la próxima vez que abras.")
        self.v.addWidget(self.motor)
        self.v.addWidget(_seccion("Tamaño de la letra"))
        self.v.addWidget(self.c_letra)
        self.v.addWidget(_parrafo("También con Ctrl y + o Ctrl y −."))
        self.v.addWidget(_seccion("Mejoras"))
        h = QHBoxLayout()
        h.addWidget(_parrafo("Descargas opcionales: separar instrumentos, encontrar mejor los coros y usar tu tarjeta NVIDIA."), 1)
        self.b_mejoras = QPushButton("Ver mejoras")
        self.b_mejoras.clicked.connect(self.mejoras)
        h.addWidget(self.b_mejoras)
        self.v.addLayout(h)
        self.v.addStretch()
        self.pie()
        self.c_aparato.activated.connect(lambda _: self.aparato.emit(self.c_aparato.currentData()))
        self.c_perfil.activated.connect(lambda _: self.perfil.emit(self.c_perfil.currentData()))
        self.c_letra.activated.connect(lambda _: self.letra.emit(self.c_letra.currentData()))

    def poner_aparatos(self, nombres: list[str], elegido: str | None) -> None:
        self.elegido = elegido
        self.c_aparato.clear()
        self.c_aparato.addItem("El que usa Windows" if os.name == "nt" else "El que usa el sistema", None)
        for n in [*nombres, *([elegido] if elegido and elegido not in nombres else [])]:
            self.c_aparato.addItem(n if n in nombres else f"{n} (no conectado)", n)
        self.c_aparato.setCurrentIndex(max(0, self.c_aparato.findData(elegido)))

    def poner_letra(self, k: float) -> None:
        cerca = min(range(self.c_letra.count()), key=lambda i: abs(self.c_letra.itemData(i) - k))
        self.c_letra.setCurrentIndex(cerca)
