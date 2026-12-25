"""Ventanas de los trabajos largos: llevar la biblioteca a otra PC, hacer un edit, aprender de mezclas de DJs e instalar mejoras.

El trabajo va en otro proceso (`app/tareas.py`). Se puede cerrar la ventana pequeña: sigue solo, y la música también.
"""

from __future__ import annotations

import os
import subprocess
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListView, QProgressBar, QPushButton

from dj_auto import modelos
from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.biblioteca import CANCION, Canciones, Fila
from dj_auto.app.ventana.dialogos import Dialogo, _parrafo, _seccion
from dj_auto.app.ventana.proceso import Proceso, modulo
from dj_auto.app.ventana.textos import corto, descarte, falla_edit, peso, reloj
from dj_auto.ficha import plano


class Trabajo(Dialogo):
    """Lo común: un proceso, su barra y el botón para cancelar."""

    nuevas = Signal()               # hay canciones listas que mostrar
    avance = Signal(str)            # resumen corto para la ventana principal; vacío si no hay trabajo

    def __init__(self, padre, titulo: str, ancho: int, orden: list[str] | None):
        super().__init__(padre, titulo, ancho)
        self.proceso = Proceso(orden or modulo("dj_auto.app.tareas"), "tareas", self)
        self.proceso.suceso.connect(self.al_suceso)
        self.proceso.termino.connect(self._sin_final)
        self.trabajando, self.que = False, ""
        self.barra, self.linea, self.detalle, self.b_parar = QProgressBar(), _parrafo("", False), _parrafo(), QPushButton("Cancelar")
        self.barra.setTextVisible(False)
        self.b_parar.clicked.connect(self.cancelar)

    def armar_avance(self) -> None:
        for w in (self.linea, self.barra, self.detalle):
            self.v.addWidget(w)
        self.descansar("")

    def empezar(self, que: str, orden: str, **datos) -> bool:
        """`que`: lo que se está haciendo, para esta ventana y la principal."""
        if self.trabajando:
            return False
        if otro := self.ocupado(self):
            self.descansar(f"Primero termino otra cosa: {otro}. Cuando acabe, intenta otra vez.")
            return False
        self.proceso.matar()    # el anterior ya dio su final; puede estar terminando de cerrarse
        self.trabajando, self.que = True, que
        self.linea.setText(f"{que}...")
        self.detalle.setText("")
        self.barra.setRange(0, 0)
        self.barra.show()
        self.b_parar.setText("Cancelar")
        self.b_parar.setEnabled(True)
        self.b_parar.show()
        self.botones(False)
        self.avance.emit(que)
        self.proceso.abrir()
        self.proceso.enviar(orden, **datos)
        return True

    def cancelar(self) -> None:
        if self.trabajando:
            self.linea.setText("Cancelando...")
            self.b_parar.setEnabled(False)
            self.proceso.cerrar()

    def descansar(self, texto: str, detalle: str = "") -> None:
        self.trabajando = False
        self.linea.setText(texto)
        self.detalle.setText(detalle)
        self.barra.hide()
        self.b_parar.hide()
        self.botones(True)
        self.avance.emit("")

    def _sin_final(self) -> None:
        if self.trabajando:
            self.descansar("Se detuvo de golpe. La música no se afecta. Puedes intentarlo otra vez.")

    def botones(self, si: bool) -> None:
        """Enciende o apaga lo que no se puede tocar mientras trabaja."""

    def al_suceso(self, x: dict) -> None:
        if x["evento"] == "progreso":
            if self.b_parar.isEnabled():
                self.barra.setRange(0, x["total"])
                self.barra.setValue(x["n"])
                self.progreso(x)
        elif x["evento"] == "espera":
            self.detalle.setText("Espero a que la PC tenga más memoria libre. La música no se afecta.")
        elif x["evento"] == "detalle":
            self.detalle.setText(x["texto"])
        elif x["evento"] == "fin":
            if x["motivo"] == "listo":
                self.terminar(x)
            elif x["motivo"] == "cancelado":
                self.cancelado()
            elif x["motivo"] == "memoria":
                self.descansar("Paré para no trabar la PC: quedaba muy poca memoria. Cierra otros programas e intenta de nuevo.")
            elif x["motivo"] == "fallo":
                self.fallar(x)
            else:
                self.descansar("No se pudo terminar. El detalle quedó en registros/tareas.log.")

    def progreso(self, x: dict) -> None:
        self.linea.setText(f"{self.que}: {x['n']} de {x['total']}" if x["total"] else f"{self.que}...")
        self.detalle.setText(corto(x["cancion"]) if x.get("cancion") else "")
        self.avance.emit(f"{self.que}: {x['n']} de {x['total']}" if x["total"] else self.que)

    def cancelado(self) -> None:
        self.descansar("Cancelado.")

    def fallar(self, x: dict) -> None:
        self.descansar(x["texto"])

    def terminar(self, x: dict) -> None:
        raise NotImplementedError


class OtraPC(Trabajo):
    MODOS = (("24", "Copia exacta"), ("16", "Más liviana: pesa menos de la mitad"), ("no", "Sin música: solo lo que ya analicé"))

    def __init__(self, padre, orden: list[str] | None = None):
        super().__init__(padre, "Llevar a otra PC", 600, orden)
        self.v.addWidget(_seccion("Llevar"))
        self.v.addWidget(_parrafo("Guarda en un solo archivo las canciones ya preparadas. En tu otra PC entran listas para mezclar, sin esperar otra vez.", False))
        self.c_genero, self.c_modo, self.b_llevar = QComboBox(), QComboBox(), QPushButton("Guardar archivo")
        for k, nombre in self.MODOS:
            self.c_modo.addItem(nombre, k)
        f = QFormLayout()
        f.addRow("Canciones", self.c_genero)
        f.addRow("Tamaño", self.c_modo)
        self.v.addLayout(f)
        self.aviso = _parrafo("", False)
        self.v.addWidget(self.aviso)
        es.marcar(self.b_llevar, principal=True)
        self.v.addWidget(self.b_llevar, alignment=Qt.AlignmentFlag.AlignLeft)
        self.v.addSpacing(6)
        self.v.addWidget(_seccion("Traer"))
        self.v.addWidget(_parrafo("Elige un archivo .djauto hecho en otra PC tuya. Las canciones entran en la lista sin parar la música. "
                                  "Lo que corregiste en esta PC se respeta.", False))
        self.b_traer = QPushButton("Elegir archivo")
        self.v.addWidget(self.b_traer, alignment=Qt.AlignmentFlag.AlignLeft)
        self.armar_avance()
        self.v.addStretch()
        self.pie(self.b_parar)
        self.c_modo.currentIndexChanged.connect(self._avisar)
        self.b_llevar.clicked.connect(self._llevar)
        self.b_traer.clicked.connect(self._traer)
        self._avisar()

    def _avisar(self) -> None:
        con_musica = self.c_modo.currentData() != "no"
        self.aviso.setText("Atención: ese archivo lleva tu música adentro. Es solo para tus otras PC: no lo publiques ni lo compartas." if con_musica else
                           "Ese archivo no lleva música: la otra PC necesita tener tus mismas canciones.")

    def poner_canciones(self, canciones: list[dict]) -> None:
        antes, cuenta = self.c_genero.currentData(), Counter(c["genero"] for c in canciones if c["genero"])
        self.c_genero.clear()
        self.c_genero.addItem(f"Todas ({len(canciones)})", None)
        for g, n in sorted(cuenta.items(), key=lambda x: plano(x[0])):
            self.c_genero.addItem(f"{g} ({n})", g)
        self.c_genero.setCurrentIndex(max(0, self.c_genero.findData(antes)))
        self.b_llevar.setEnabled(bool(canciones) and not self.trabajando)

    def botones(self, si: bool) -> None:
        self.b_llevar.setEnabled(si and self.c_genero.count() > 0)
        for w in (self.b_traer, self.c_genero, self.c_modo):
            w.setEnabled(si)

    def _a_donde(self) -> str:
        """Pregunta antes de reemplazar un archivo que ya existe."""
        d = QFileDialog(self, "Guardar para otra PC", str(Path.home()), "Biblioteca de DJ AUTO (*.djauto)")
        d.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        d.setDefaultSuffix("djauto")
        d.selectFile(f"DJ AUTO {self.c_genero.currentData() or 'todas'}")
        return d.selectedFiles()[0] if d.exec() else ""

    def _de_donde(self) -> str:
        return QFileDialog.getOpenFileName(self, "Elige el archivo de tu otra PC", str(Path.home()), "Biblioteca de DJ AUTO (*.djauto)")[0]

    def _llevar(self) -> None:
        if archivo := self._a_donde():
            self.empezar("Guardando canciones", "exportar", archivo=archivo, genero=self.c_genero.currentData(), capas=self.c_modo.currentData())

    def _traer(self) -> None:
        if archivo := self._de_donde():
            self.empezar("Trayendo canciones", "importar", archivo=archivo)

    def progreso(self, x: dict) -> None:
        super().progreso(x)
        if x.get("bytes"):
            self.detalle.setText(f"El archivo pesará unos {peso(x['bytes'])}.")
        if x.get("entro"):
            self.nuevas.emit()

    def cancelado(self) -> None:
        traia = self.que.startswith("Trayendo")
        self.descansar("Cancelado. Las canciones que ya habían entrado se quedan." if traia else "Cancelado. No quedó ningún archivo a medias.")
        if traia:
            self.nuevas.emit()

    def terminar(self, x: dict) -> None:
        if "archivo" in x:
            lleva = f"\nLleva la música de {x['con_capas']}: úsalo solo entre tus PC." if x["con_capas"] else ""
            return self.descansar(f"Listo: {x['canciones']} canciones, {peso(x['bytes'])}.", f"{x['archivo']}{lleva}\nCópialo a la otra PC, abre DJ AUTO y toca Otra PC, Elegir archivo.")
        entraron, partes = x["nuevas"] + x["completadas"], []
        if x["iguales"]:
            partes.append(f"{x['iguales']} ya las tenías.")
        if x["sin_musica"]:
            partes.append(f"{x['sin_musica']} entraron sin su archivo original: se mezclan igual.")
        if x["errores"]:
            partes += [f"{len(x['errores'])} no se {'pudo' if len(x['errores']) == 1 else 'pudieron'} usar:"] + [f"{corto(e['cancion'])}: {e['texto']}" for e in x["errores"][:5]]
        self.descansar(f"Listo: {'entró 1 canción' if entraron == 1 else f'entraron {entraron} canciones'}." if entraron else "No entró ninguna canción nueva.", "\n".join(partes))
        self.nuevas.emit()


class _Elegir(Fila):
    """La misma fila de la biblioteca; aquí el botón elige y vuelve a soltar."""

    def __init__(self, vista):
        super().__init__(vista)
        self.accion = "Elegir"

    def editorEvent(self, ev, modelo, opcion, i) -> bool:
        if ev.type() == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton \
                and self._boton(opcion.rect, modelo.sonando).contains(ev.position().toPoint()):
            self.pedida.emit(i.data(CANCION))
            return True
        return False


class Edit(Trabajo):
    """Varias canciones cantan sobre un solo ritmo, en un archivo para guardar."""

    def __init__(self, padre, cfg: dict, orden: list[str] | None = None):
        super().__init__(padre, "Hacer un edit", 680, orden)
        self.cfg, self.minimo, self.maximo = cfg, *cfg["con_base"]["canciones"]
        self.elegidas: dict[str, dict] = {}
        self.antes, self.semilla, self.archivos = None, 1, []
        self.v.addWidget(_parrafo(f"Los coros de {self.minimo} a {self.maximo} canciones sobre un solo ritmo, en un archivo WAV y MP3. "
                                  "Elige el ritmo y las canciones; lo demás lo hago yo.", False))
        self.c_ritmo, self.b_ritmo = QComboBox(), QPushButton("Usar el ritmo de la marcada")
        self.c_ritmo.setAccessibleName("Ritmo")
        self.b_ritmo.setToolTip("Marca una canción de la lista y toca aquí para que su ritmo sea la base")
        h = QHBoxLayout()
        h.addWidget(QLabel("Ritmo"))
        h.addWidget(self.c_ritmo, 1)
        h.addWidget(self.b_ritmo)
        self.v.addLayout(h)
        self.buscar, self.modelo, self.vista = QLineEdit(), Canciones(), QListView()
        self.buscar.setPlaceholderText("Buscar canción, artista o género")
        self.buscar.setClearButtonEnabled(True)
        self.vista.setModel(self.modelo)
        self.fila = _Elegir(self.vista)
        self.vista.setItemDelegate(self.fila)
        self.vista.setUniformItemSizes(True)
        self.vista.setMouseTracking(True)
        self.vista.setMinimumHeight(170)
        self.vista.setAccessibleName("Canciones para el edit")
        self.vista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.v.addWidget(self.buscar)
        self.v.addWidget(self.vista, 1)
        self.dichas, self.b_vaciar, self.b_hacer = _parrafo("", False), es.marcar(QPushButton("Quitar todas"), plano=True), QPushButton("Hacer el edit")
        es.marcar(self.b_hacer, principal=True)
        h = QHBoxLayout()
        h.addWidget(self.dichas, 1)
        h.addWidget(self.b_vaciar)
        h.addWidget(self.b_hacer)
        self.v.addLayout(h)
        self.armar_avance()
        self.b_ver = QPushButton("Mostrar el archivo")
        self.b_ver.hide()
        self.b_ver.clicked.connect(self._mostrar)
        self.pie(self.b_parar, self.b_ver)
        self.bajo = 640
        for b in self.findChildren(QPushButton):    # Enter en la búsqueda o en la lista no aprieta ningún botón
            b.setAutoDefault(False)
        self.buscar.textChanged.connect(lambda s: self.modelo.filtrar(None, s))
        self.fila.pedida.connect(self.elegir)
        self.vista.activated.connect(lambda i: self.elegir(i.data(CANCION)))
        self.vista.selectionModel().currentChanged.connect(lambda i, _: self.b_ritmo.setEnabled(i.isValid() and not self.trabajando))
        self.b_ritmo.clicked.connect(self._ritmo_de)
        self.b_vaciar.clicked.connect(lambda: (self.elegidas.clear(), self._contar()))
        self.b_hacer.clicked.connect(self._hacer)
        self._contar()

    def poner_canciones(self, canciones: list[dict], tintas: dict) -> None:
        listas = [c for c in canciones if c["lista"]]
        self.fila.tintas = tintas
        self.modelo.cargar(listas)
        hay, vivas, elegido = {plano(c["genero"]) for c in listas}, {c["id"]: c for c in listas}, self.c_ritmo.currentData()
        suelta = next((self.c_ritmo.itemData(n) for n in range(self.c_ritmo.count()) if self.c_ritmo.itemData(n) in vivas), None)
        self.c_ritmo.clear()
        for clave, g in self.cfg["con_base"]["ritmos"].items():
            if plano(g) in hay:
                self.c_ritmo.addItem(g, clave)
        if suelta:
            self.c_ritmo.addItem(f"El de {vivas[suelta]['titulo']}", suelta)
        self.c_ritmo.setCurrentIndex(max(0, self.c_ritmo.findData(elegido)))
        self.elegidas = {k: vivas[k] for k in self.elegidas if k in vivas}
        self._contar()

    def elegir(self, c: dict) -> None:
        if self.trabajando:
            return
        if self.elegidas.pop(c["id"], None) is None:
            if len(self.elegidas) >= self.maximo:
                return self._contar(f"Máximo {self.maximo}: quita una para poner otra. ")
            self.elegidas[c["id"]] = c
        self._contar()

    def _contar(self, antes: str = "") -> None:
        n = len(self.elegidas)
        self.modelo.marcar({k: "Elegida" for k in self.elegidas}, False)
        self.dichas.setText(antes + (f"{n} de {self.maximo}: " + ", ".join(c["titulo"] for c in self.elegidas.values()) if n else f"Elige al menos {self.minimo} canciones."))
        self.botones(not self.trabajando)

    def _ritmo_de(self) -> None:
        c = self.vista.currentIndex().data(CANCION)
        if not c:
            return
        for n in reversed(range(self.c_ritmo.count())):     # solo una canción a la vez en la lista de ritmos
            if self.c_ritmo.itemData(n) not in self.cfg["con_base"]["ritmos"]:
                self.c_ritmo.removeItem(n)
        self.c_ritmo.addItem(f"El de {c['titulo']}", c["id"])
        self.c_ritmo.setCurrentIndex(self.c_ritmo.count() - 1)

    def botones(self, si: bool) -> None:
        self.b_hacer.setEnabled(si and len(self.elegidas) >= self.minimo and self.c_ritmo.count() > 0)
        self.b_ritmo.setEnabled(si and self.vista.currentIndex().isValid())
        self.b_vaciar.setVisible(bool(self.elegidas))
        for w in (self.c_ritmo, self.b_vaciar):
            w.setEnabled(si)

    def _hacer(self) -> None:
        pedido = self.c_ritmo.currentData(), tuple(self.elegidas)
        # Repetir lo mismo da otra versión, con otros remates; la anterior se conserva
        self.semilla = self.semilla + 1 if pedido == self.antes else 1
        if self.empezar("Haciendo el edit", "edit", ritmo=pedido[0], canciones=list(pedido[1]), semilla=self.semilla):
            self.antes = pedido
            self.b_ver.hide()

    def progreso(self, x: dict) -> None:
        self.barra.setRange(0, x["total"] + 1)    # la última parte es armar todo
        self.barra.setValue(x["n"])
        self.detalle.setText(f"Lista: {corto(x['cancion'])}" if x.get("cancion") else "Ya elegí el ritmo. Ahora busco el coro de cada canción.")
        self.avance.emit(self.que)

    @staticmethod
    def _fuera(descartadas: list[dict]) -> list[str]:
        return [f"No entró {corto(d['nombre'])}: {descarte(d['motivo'])}." for d in descartadas]

    def fallar(self, x: dict) -> None:
        self.antes = None
        self.descansar(falla_edit(x["texto"]), "\n".join(self._fuera(x.get("descartadas", []))))

    def cancelado(self) -> None:
        self.antes = None
        super().cancelado()

    def terminar(self, x: dict) -> None:
        self.archivos = x["archivos"]
        ruta = Path(self.archivos[0])
        partes = [f"Entraron: {', '.join(map(corto, x['canciones']))}.", *self._fuera(x["descartadas"]), *([x["aviso"]] if x["aviso"] else []),
                  f"Guardado en {ruta.parent}: {', '.join(Path(a).name for a in self.archivos)}", "Cumple lo que sé medir. Escúchalo tú para saber si te gusta; si no, toca otra vez y hago otra versión."]
        self.descansar(f"Listo: {reloj(x['duracion_s'])} sobre el ritmo de {corto(x['base'])}.", "\n".join(partes))
        self.b_ver.show()

    def _mostrar(self) -> None:
        if self.archivos and os.path.exists(self.archivos[0]):
            subprocess.Popen(f'explorer /select,"{Path(self.archivos[0])}"')


class Maestros(Trabajo):
    """Mezclas largas hechas por DJs, para que el programa vea cómo pasan de una canción a otra."""

    ETAPAS = {"biblioteca": "Preparo tus canciones para compararlas", "abre": "Abro la mezcla", "escucha": "Sigo su ritmo", "reconoce": "Busco qué canciones tuyas suenan",
              "mide": "Mido los cambios:"}

    def __init__(self, padre, orden: list[str] | None = None):
        super().__init__(padre, "Aprender de DJs", 600, orden)
        self.v.addWidget(_parrafo("Elige mezclas completas hechas por DJs, de una, dos o tres horas. Busco en ellas tus canciones y mido cómo pasa el DJ de una a otra: "
                                  "cuánto duran juntas y cuándo cambia cada instrumento.", False))
        self.v.addWidget(_parrafo("Aprendo más si la mezcla usa canciones que ya tienes aquí. No guardo su audio, solo las medidas, y nada sale de esta PC."))
        self.b_elegir = es.marcar(QPushButton("Elegir mezclas"), principal=True)
        self.v.addWidget(self.b_elegir, alignment=Qt.AlignmentFlag.AlignLeft)
        self.armar_avance()
        self.v.addStretch()
        self.pie(self.b_parar)
        self.b_elegir.clicked.connect(self._leer)

    def botones(self, si: bool) -> None:
        self.b_elegir.setEnabled(si)

    def _cuales(self) -> list[str]:
        tipos = "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.wma *.mp4 *.webm *.mkv"
        return QFileDialog.getOpenFileNames(self, "Elige mezclas hechas por DJs", str(Path.home()), f"Mezclas ({tipos})")[0]

    def _leer(self) -> None:
        if archivos := self._cuales():
            self.empezar("Aprendiendo de DJs", "maestros", archivos=archivos)

    def progreso(self, x: dict) -> None:
        cual = f" (mezcla {x['numero']} de {x['de']})" if x["de"] > 1 and x["numero"] else ""
        self.linea.setText(f"{self.que}: {x['n']} %{cual}")
        cuanto = f" {int(x['hecho'])} de {int(x['partes'])}" if x["etapa"] == "mide" else ""
        self.detalle.setText(f"{self.ETAPAS[x['etapa']]}{cuanto}. {x['cancion']}".strip())
        self.avance.emit(f"{self.que}: {x['n']} %")

    def cancelado(self) -> None:
        self.descansar("Cancelado. Lo de las mezclas que ya había terminado se queda.")

    def terminar(self, x: dict) -> None:
        malas = "\n".join(f"{nombre}: {texto}" for nombre, texto in x["errores"])
        if not x["nuevas"]:
            return self.descansar("No pude leer esas mezclas." if malas else "Esas mezclas ya las había leído.", malas)
        r, faltan = x["resumen"], "\n".join(f"En {nombre} no reconocí: {tramos}." for nombre, tramos in x.get("faltan", ()))
        self.descansar(f"Listo: medí {x['cambios']} {'cambio' if x['cambios'] == 1 else 'cambios'} entre canciones tuyas." if x["cambios"] else
                       "Terminé, pero no encontré ningún cambio entre dos canciones tuyas. Agrega música que suene en esa mezcla y elígela otra vez.",
                       f"En total llevo {r['mezclas']} {'mezcla' if r['mezclas'] == 1 else 'mezclas'} y {r['cambios']} cambios. Mira el detalle en Lo que aprendió." + "".join(f"\n{t}" for t in (faltan, malas) if t))


class Mejoras(Trabajo):
    """Descargas opcionales. Ninguna empieza sola."""

    NOMBRES = {"demucs": "Separar voz e instrumentos", "songformer": "Encontrar mejor los coros", "cuda": "Usar la tarjeta NVIDIA"}
    FALTA = {"demucs": "Falta. Hace falta para preparar música nueva.", "songformer": "No está. Por ahora los coros se estiman.",
             "cuda": "No está. Por ahora todo corre en el procesador."}

    def __init__(self, padre, orden: list[str] | None = None):
        super().__init__(padre, "Mejoras", 620, orden)
        self.estado: dict | None = None
        self.v.addWidget(_parrafo("Son descargas de internet y son opcionales. Ninguna empieza hasta que toques su botón. La música sigue mientras se instalan.", False))
        self.filas: dict[str, tuple[QLabel, QPushButton]] = {}
        for cual, nombre in self.NOMBRES.items():
            q, b = _parrafo("Revisando...", False), QPushButton("Descargar e instalar")
            b.setAccessibleName(f"Descargar e instalar: {nombre}")
            b.clicked.connect(lambda _, c=cual: self.instalar(c))
            h = QHBoxLayout()
            h.addWidget(q, 1)
            h.addWidget(b)
            self.v.addWidget(_seccion(nombre))
            self.v.addWidget(_parrafo(f"{modelos.AVISOS[cual]} Pide {str(modelos.PESO_GB[cual]).replace('.', ',')} GB libres en el disco."))
            self.v.addLayout(h)
            self.filas[cual] = q, b
        self.armar_avance()
        self.v.addStretch()
        self.pie(self.b_parar)
        # Mirar qué hay no descarga nada y dura un momento: va aparte para no mezclarse con una instalación
        self.mirar = Proceso(orden or modulo("dj_auto.app.tareas"), "mejoras", self)
        self.mirar.suceso.connect(lambda x: x["evento"] == "fin" and x["motivo"] == "listo" and self.poner(x["estado"]))
        self.mirar.termino.connect(lambda: self.estado is None and self._no_se())

    def revisar(self) -> None:
        self.b_cerrar.setFocus()    # que un Enter distraído no empiece una descarga
        if not self.mirar.vivo() and not self.trabajando:
            self.mirar.abrir()
            self.mirar.enviar("mejoras")

    def _no_se(self) -> None:
        for q, _ in self.filas.values():
            q.setText("No pude revisar si está instalado. Cierra esta ventana y ábrela otra vez.")

    def poner(self, estado: dict) -> None:
        self.estado, tarjeta = estado, estado["tarjeta"] and estado["tarjeta"].split(",")[0]
        for cual, (q, _) in self.filas.items():
            if cual == "cuda" and not tarjeta:
                q.setText("No encontré una tarjeta NVIDIA en esta PC: no hace falta.")
            elif estado[cual]:
                q.setText(f"Listo: ya puede usar tu {tarjeta}." if cual == "cuda" else "Listo.")
            else:
                q.setText(self.FALTA[cual])
        self.botones(not self.trabajando)

    def botones(self, si: bool) -> None:
        for cual, (_, b) in self.filas.items():
            falta = bool(self.estado) and not self.estado[cual] and (cual != "cuda" or bool(self.estado["tarjeta"]))
            b.setVisible(falta)
            b.setEnabled(si and falta)

    def instalar(self, cual: str) -> None:
        self.empezar("Instalando una mejora", "instalar", cual=cual)

    def progreso(self, x: dict) -> None:
        self.linea.setText(f"Descargando: {peso(x['bytes'])} de {peso(x['de'])}")
        self.avance.emit(f"Descargando: {x['n']} %")

    def cancelado(self) -> None:
        self.descansar("Cancelado. Si vuelves a intentarlo, los archivos grandes siguen donde quedaron.")
        QTimer.singleShot(0, self, self.revisar)

    def terminar(self, x: dict) -> None:
        self.descansar("Listo. Se usará la próxima vez que abras DJ AUTO." if x["cual"] == "cuda" else "Listo. Se usará con la próxima música que agregues.")
        self.proceso.termino.connect(self.revisar, Qt.ConnectionType.SingleShotConnection)
