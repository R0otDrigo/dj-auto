"""La ventana principal. Solo muestra y manda órdenes: la música vive en otro proceso y no depende de esta."""

from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QVBoxLayout, QWidget

from dj_auto import ajustes, canal
from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.biblioteca import PanelBiblioteca
from dj_auto.app.ventana.controles import BarraVoto, Mandos
from dj_auto.app.ventana.dialogos import Agregar, Ajustes, Aprendido
from dj_auto.app.ventana.escenario import Escenario
from dj_auto.app.ventana.lateral import Avisos, Cola
from dj_auto.app.ventana.proceso import Proceso, modulo
from dj_auto.app.ventana.textos import breve, frase, opciones
from dj_auto.app.ventana.trabajos import Edit, Maestros, Mejoras, OtraPC

MINIMO = QSize(1024, 680)


class Ventana(QMainWindow):
    def __init__(self, cfg: dict, orden: list[str] | None = None, orden_agregar: list[str] | None = None, orden_tareas: list[str] | None = None):
        super().__init__()
        self.cfg, self.app, self.puestos = cfg, cfg["app"], ajustes.leer()
        self.fase, self.estado, self.escala = "cargando", {}, 0.0
        self.preparando = ""            # qué se pidió: "musica" o "entrenar"
        self.canciones: list[dict] = []
        self.ultimo_inicio: str | None = None   # para seguir con lo mismo si el motor se cae
        self.al_volver: str | None = None
        self.caidas = float("-inf")     # cuándo murió el motor la última vez
        self.rescate = ""               # canción que sigue sonando sola mientras el motor vuelve
        self.silencio = 0                       # segundos sin noticias del motor
        self.llego = 0.0                        # cuándo llegó el último estado
        self.caido = self.cerrando = False
        self.confirmar = True
        self.ultimo_pedido = ("", 0.0)
        self.setWindowTitle("DJ AUTO")
        self.setWindowIcon(es.icono())
        self.setMinimumSize(MINIMO)
        self.resize(1280, 800)
        self.lado = QTimer(self, singleShot=True, interval=0)      # después de que la ventana termine de acomodarse
        self.lado.timeout.connect(self._repartir_lado)
        self._armar(orden_agregar, orden_tareas)
        self._atajos()
        self.agrandar(self.puestos["texto"])

        self.motor = Proceso(orden or modulo("dj_auto.motor.servicio"), "motor", self)
        self.motor.suceso.connect(self.al_suceso)
        self.motor.murio.connect(self.al_morir)
        self.motor.termino.connect(self._al_terminar)
        self.pulso = QTimer(self, interval=1000)
        self.pulso.timeout.connect(self._vigilar)
        self.pulso.start()
        self.suave = QTimer(self, interval=250)
        self.suave.timeout.connect(self._avanzar)
        self.suave.start()
        self.recarga = QTimer(self, singleShot=True, interval=2500)   # muchas canciones nuevas, una sola recarga
        self.recarga.timeout.connect(lambda: self.motor.enviar("recargar"))
        self.motor.abrir()
        self._mostrar()

    # Piezas

    def _armar(self, orden_agregar, orden_tareas) -> None:
        self.escenario, self.voto = Escenario(), BarraVoto(self.app["volver_votar_s"] * 1000)
        self.mandos = Mandos(self.puestos["ritmo"], self.puestos["volumen"])
        self.biblioteca, self.avisos, self.cola = PanelBiblioteca(), Avisos(), Cola()
        self.agregar, self.otra_pc = Agregar(self, orden_agregar), OtraPC(self, orden_tareas)
        self.edit, self.maestros, self.mejoras = Edit(self, self.cfg, orden_tareas), Maestros(self, orden_tareas), Mejoras(self, orden_tareas)
        self.trabajos = self.agregar, self.otra_pc, self.edit, self.maestros, self.mejoras     # de a uno: así ninguno deja sin fuerza a la música
        self.resumen, self.activo = "", self.agregar
        self.ajustes = self.aprendido = None    # se crean al abrirlos

        self.marca = marca = QLabel("DJ AUTO")
        marca.setObjectName("marca")
        self.trabajo = es.marcar(QPushButton(), plano=True)
        self.trabajo.hide()
        self.b_agregar, self.b_edit, self.b_otra_pc = QPushButton("Agregar música"), QPushButton("Hacer un edit"), QPushButton("Otra PC")
        self.b_aprendio, self.b_ajustes = QPushButton("Lo que aprendió"), QPushButton("Ajustes")
        self.b_edit.setToolTip("Varias canciones sobre un solo ritmo, en un archivo")
        self.b_otra_pc.setToolTip("Llevar tus canciones preparadas a otra PC, o traerlas")
        self.b_otra_pc.setAccessibleName("Llevar a otra PC")
        arriba = QHBoxLayout()
        arriba.setSpacing(8)
        arriba.addWidget(marca)
        arriba.addStretch()
        self.arriba = self.trabajo, self.b_agregar, self.b_edit, self.b_otra_pc, self.b_aprendio, self.b_ajustes
        for b in self.arriba:
            arriba.addWidget(b)

        self.columna = QWidget()
        lado = QVBoxLayout(self.columna)
        lado.setContentsMargins(0, 0, 0, 0)
        lado.setSpacing(12)
        lado.addWidget(self.avisos)
        lado.addWidget(self.cola, 1)
        self.cola.setMinimumHeight(90)
        abajo = QHBoxLayout()
        abajo.setSpacing(18)
        abajo.addWidget(self.biblioteca, 1)
        abajo.addWidget(self.columna)

        fondo = QWidget()
        fondo.setObjectName("fondo")
        v = QVBoxLayout(fondo)
        v.setContentsMargins(18, 12, 18, 14)
        v.setSpacing(10)
        v.addLayout(arriba)
        v.addWidget(self.escenario, 4)
        v.addWidget(self.mandos)
        v.addWidget(self.voto)
        v.addSpacing(2)
        v.addLayout(abajo, 6)
        self.setCentralWidget(fondo)

        self.b_agregar.clicked.connect(self.abrir_agregar)
        self.trabajo.clicked.connect(lambda: self._ver(self.activo))
        self.b_edit.clicked.connect(lambda: self._ver(self.edit))
        self.b_otra_pc.clicked.connect(lambda: self._ver(self.otra_pc))
        self.b_aprendio.clicked.connect(self.abrir_aprendido)
        self.b_ajustes.clicked.connect(self.abrir_ajustes)
        for d in self.trabajos:
            d.ocupado = self._ocupado
            d.avance.connect(lambda s, d=d: self._avance(d, s))
        for d in (self.agregar, self.otra_pc):
            d.nuevas.connect(lambda: self.recarga.isActive() or self.recarga.start())
        self.mandos.empezar.connect(self.empezar)
        self.mandos.pausar.connect(lambda: self.motor.enviar("pausa"))
        self.mandos.seguir.connect(lambda: self.motor.enviar("seguir"))
        self.mandos.mezclar.connect(lambda: self.motor.enviar("siguiente"))
        self.mandos.parar.connect(lambda: self.motor.enviar("parar"))
        self.mandos.volumen.connect(self._volumen)
        self.mandos.ritmo.connect(self._ritmo)
        self.voto.votar.connect(lambda n, buena, s, muy: self.motor.enviar("votar", numero=n, buena=buena, comentario=s, **({"muy": True} if muy else {})))
        self.voto.guardar.connect(lambda n: self.motor.enviar("guardar", numero=n))
        self.voto.no_van.connect(lambda n: self.motor.enviar("no_van", numero=n))
        self.voto.pasar.connect(lambda: self.fase == "entrenando" and self.motor.enviar("siguiente"))
        self.mandos.entrenar.connect(self.entrenar)
        self.mandos.repetir.connect(lambda: self.motor.enviar("repetir"))
        self.avisos.cambio.connect(self.lado.start)
        self.avisos.elegir.connect(lambda orden, datos: self.motor.enviar(orden, **datos))
        self.cola.quitar.connect(lambda n: self.motor.enviar("quitar", n=n))
        self.biblioteca.pedir_cancion.connect(lambda c: self.pedir(c["id"], c["id"]))
        self.biblioteca.pedir_genero.connect(lambda g: self.pedir(g))
        self.biblioteca.cambio.connect(self._que_empieza)
        self.escenario.mensaje.boton.clicked.connect(self._accion)
        self.escenario.mensaje.otro.clicked.connect(self._otra_accion)
        self.guardar = QTimer(self, singleShot=True, interval=600)   # el deslizador cambia muchas veces por segundo
        self.guardar.timeout.connect(lambda: ajustes.guardar(volumen=self.mandos.deslizador.value()))

    def _atajos(self) -> None:
        def atajo(teclas, como):
            for t in teclas.split(" "):
                QShortcut(QKeySequence(t), self, como)

        atajo("Ctrl+F", lambda: (self.biblioteca.buscar.setFocus(), self.biblioteca.buscar.selectAll()))
        atajo("Ctrl+M", lambda: self.mandos.b_mezclar.isVisible() and self.mandos.b_mezclar.click())
        atajo("Ctrl+1", lambda: self.voto.buena.isVisible() and self.voto.buena.click())
        atajo("Ctrl+2", lambda: self.voto.mala.isVisible() and self.voto.mala.click())
        atajo("Ctrl+3", lambda: self.voto.muy.isVisible() and self.voto.muy.click())
        atajo("Ctrl+4", lambda: self.voto.pareja.isVisible() and self.voto.pareja.click())
        atajo("Ctrl+G", lambda: self.voto.guarda.isVisible() and self.voto.guarda.click())
        atajo("Ctrl+Up", lambda: self.mandos.deslizador.setValue(self.mandos.deslizador.value() + 5))
        atajo("Ctrl+Down", lambda: self.mandos.deslizador.setValue(self.mandos.deslizador.value() - 5))
        atajo("Ctrl++ Ctrl+=", lambda: self.cambiar_letra(self.escala + 0.15))
        atajo("Ctrl+-", lambda: self.cambiar_letra(self.escala - 0.15))
        atajo("Esc", self.biblioteca.buscar.clear)

    def keyPressEvent(self, ev) -> None:
        """Espacio pausa, salvo que alguien esté escribiendo o tenga un botón elegido: esos lo usan antes."""
        if ev.key() == Qt.Key.Key_Space and self.fase in ("sonando", "entrenando") and not isinstance(QApplication.focusWidget(), QLineEdit):
            self.mandos.alternar()
        else:
            super().keyPressEvent(ev)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._acomodar()

    def _acomodar(self) -> None:
        self.avisos.acomodar(2 if self.height() >= 680 + 110 * self.escala else 1)
        self._cabecera()
        self.lado.start()

    def _repartir_lado(self) -> None:
        """Una pregunta sobre un pedido se ve entera. Si no alcanza el espacio, la lista de pedidos espera a que se responda."""
        self.cola.setVisible(self.avisos.repartir(self.columna.height(), self.cola.minimumHeight()))

    def _cabecera(self) -> None:
        """Con poco ancho, lo que está en marcha importa más que el nombre del programa, que ya está en el borde de la ventana."""
        quedan = self.width() - 36 - sum(b.sizeHint().width() + 8 for b in self.arriba[1:])
        entero = self.trabajo.fontMetrics().horizontalAdvance(self.resumen) + round(22 * self.escala)
        self.marca.setVisible(not self.resumen or quedan - self.marca.sizeHint().width() - 16 > entero)
        self.trabajo.setMaximumWidth(max(40, quedan - 16))
        dice = self.resumen if entero <= quedan - 16 else self.resumen.split(": ")[-1]      # si no cabe, queda la cuenta: "12 de 40"
        self.trabajo.setText(self.trabajo.fontMetrics().elidedText(dice, Qt.TextElideMode.ElideRight, max(20, quedan - round(38 * self.escala))))
        self.trabajo.setToolTip(self.resumen)

    def agrandar(self, escala: float) -> None:
        escala = min(1.3, max(1.0, round(escala, 2)))
        if escala == self.escala:
            return
        self.escala = escala
        self.setStyleSheet(es.hoja(escala))
        self.columna.setFixedWidth(round(296 + 60 * (escala - 1)))
        self.escenario.setMinimumHeight(round(196 * (1 + 0.4 * (escala - 1))))
        for w in (self.escenario, self.mandos, self.voto, self.biblioteca):
            w.agrandar(escala)
        self._acomodar()

    def cambiar_letra(self, escala: float) -> None:
        self.agrandar(escala)
        ajustes.guardar(texto=self.escala)
        if self.ajustes:
            self.ajustes.poner_letra(self.escala)

    # Lo que pide la persona

    def empezar(self) -> None:
        inicio = self._inicio()
        if inicio:
            self._empezar(inicio[0])

    def _inicio(self) -> tuple[str, str] | None:
        """Con qué empezaría y cómo se dice: la canción elegida, el género elegido o el que más canciones tiene."""
        c, g = self.biblioteca.cancion(), self.biblioteca.genero()
        if c and c["lista"]:
            return c["id"], c["titulo"]
        listas = [x["genero"] for x in self.canciones if x["lista"] and x["genero"]]
        if not g or g not in listas:
            g = max(set(listas), key=listas.count, default=None) if g is None else None
        return (g, g) if g else None

    def _empezar(self, inicio: str) -> None:
        if self.caido:
            return self.reiniciar(inicio)
        if self.fase == "cargando" and self.motor.vivo():   # se guarda y empieza apenas el motor esté listo
            self.al_volver = inicio
            return self._mostrar()
        if self.fase in ("listo", "entrenando") and self.motor.enviar("empezar", inicio=inicio, ritmo=self._ritmo_elegido()):
            self.ultimo_inicio, self.fase, self.preparando = inicio, "preparando", "musica"
            self.voto.olvidar()
            self._mostrar()

    def entrenar(self) -> None:
        if self.fase == "listo" and self.motor.enviar("entrenar"):
            self.fase, self.preparando = "preparando", "entrenar"
            self.voto.olvidar()
            self._mostrar()

    def pedir(self, texto: str, id: str = "") -> None:
        """Pide mientras suena; si no suena nada, empieza con eso."""
        antes, self.ultimo_pedido = self.ultimo_pedido, (texto, time.monotonic())
        if antes[0] == texto and time.monotonic() - antes[1] < 0.8:
            return   # doble toque
        if self.fase == "sonando":
            self.motor.enviar("pedir", **({"id": id} if id else {"texto": texto}))
        else:
            self._empezar(texto)

    def _volumen(self, v: int) -> None:
        self.motor.enviar("volumen", valor=v / 100)
        self.guardar.start()

    def _ritmo(self, clave: str) -> None:
        self.motor.enviar("ritmo", nombre=clave)
        ajustes.guardar(ritmo=clave)

    def _ritmo_elegido(self) -> str:
        return self.mandos.grupo.checkedButton().clave

    def _accion(self) -> None:
        if self.caido:
            self.reiniciar()
        elif not self.canciones:
            self.abrir_agregar()
        else:
            self.empezar()

    def _otra_accion(self) -> None:
        self.reiniciar(self.ultimo_inicio)

    def _ver(self, d) -> None:
        self._repartir()
        d.show()
        d.raise_()

    def abrir_agregar(self) -> None:
        self._ver(self.agregar)

    def abrir_mejoras(self) -> None:
        self._ver(self.mejoras)
        self.mejoras.revisar()

    def _repartir(self) -> None:
        """Las ventanas de trabajos muestran las mismas canciones que la principal."""
        self.otra_pc.poner_canciones(self.canciones)
        self.edit.poner_canciones(self.canciones, self.biblioteca.tintas)

    def _ocupado(self, quien) -> str:
        return next((d.que for d in self.trabajos if d is not quien and d.trabajando), "").lower()

    def _avance(self, d, texto: str) -> None:
        if not texto and d is not self.activo:
            return
        self.activo, self.resumen = d, texto
        self.trabajo.setVisible(bool(texto))
        self._cabecera()

    def abrir_aprendido(self) -> None:
        if not self.aprendido:
            self.aprendido = Aprendido(self)
            self.aprendido.olvidar.connect(lambda clave: self.motor.enviar("olvidar", clave=clave))
            self.aprendido.si_van.connect(lambda ids: self.motor.enviar("si_van", ids=ids))
            self.aprendido.maestros.connect(lambda: self._ver(self.maestros))
        self.aprendido.show()
        self.aprendido.raise_()
        self.motor.enviar("aprendido")
        self.motor.enviar("guardadas")
        self.motor.enviar("parejas")

    def abrir_ajustes(self) -> None:
        if not self.ajustes:
            a = self.ajustes = Ajustes(self)
            a.aparato.connect(lambda n: (ajustes.guardar(salida=n), self.motor.enviar("salida", aparato=n)))
            a.letra.connect(self.cambiar_letra)
            a.perfil.connect(self._perfil)
            a.revisar.connect(lambda: self.motor.enviar("aparatos"))
            a.mejoras.connect(self.abrir_mejoras)
        self.ajustes.show()
        self.ajustes.raise_()
        self.motor.enviar("aparatos")

    def _perfil(self, nombre: str) -> None:
        if nombre == ajustes.leer()["perfil"]:
            return
        ajustes.guardar(perfil=nombre)
        if self.fase == "listo":
            self.reiniciar()
        else:
            self.avisos.poner("aviso", "El cambio se aplica cuando cierres y abras el programa. La música sigue.")

    # Lo que cuenta el motor

    def al_suceso(self, x: dict) -> None:
        self.silencio = 0
        if self.caido:    # estaba trabado y volvió
            self.caido = False
            self._quitar_errores()
        evento = x["evento"]
        if evento == "estado":
            self._al_estado(x)
        elif evento == "biblioteca":
            self.canciones = x["canciones"]
            self.biblioteca.cargar(self.canciones)
            if self.edit.isVisible() or self.otra_pc.isVisible():
                self._repartir()
            self.cola.tintas = self.escenario.cartel.tintas = self.biblioteca.tintas
            self._mostrar()
        elif evento == "aprendido" and self.aprendido:
            self.aprendido.poner(x)
        elif evento == "guardadas":
            if self.aprendido:
                self.aprendido.poner_guardadas(x["lista"])
        elif evento == "parejas":
            if self.aprendido:
                self.aprendido.poner_parejas(x["lista"])
        elif evento == "aparatos" and self.ajustes:
            self.ajustes.poner_aparatos(x["lista"], x["elegido"])
        elif texto := frase(x):
            hay = opciones(x)
            self.avisos.poner(evento, texto, hay, breve(x) if hay else "")

    def _avanzar(self) -> None:
        """Un cálculo pesado puede dejar al motor callado unos segundos. La música sigue: los relojes de la pantalla también."""
        va, e = time.monotonic() - self.llego, self.estado
        if self.fase in ("sonando", "entrenando") and e.get("cancion") and not e.get("pausa") and 0.4 < va < self.app["sin_respuesta_s"]:
            p = e.get("proxima")
            self.escenario.cartel.poner(e | {"posicion": min(e["duracion"], e["posicion"] + va), "proxima": p and p | {"faltan": max(0.0, p["faltan"] - va)}})

    def _al_estado(self, x: dict) -> None:
        antes, self.fase, self.estado, self.llego = self.fase, x["fase"], x, time.monotonic()
        if self.al_volver and self.fase == "listo":
            inicio, self.al_volver = self.al_volver, None
            return self._empezar(inicio)
        self.mandos.poner(self.fase, x.get("pausa", False), x.get("apurado", False))
        suena = self._suena()
        if suena:
            self.escenario.sonar(x)
        if antes != self.fase or not suena:
            self._mostrar()
        self.cola.poner(x.get("pedidos", []), x.get("ruta", []), self.fase == "sonando")
        self.avisos.pedidos({p["n"] for p in x.get("pedidos", [])})
        marcas = {}
        if self.fase in ("sonando", "entrenando") and suena:
            nombres = {p["nombre"] for p in x["pedidos"]}
            if nombres:
                marcas = {c["id"]: "Pedida" for c in self.canciones if " - ".join(s for s in (c["artista"], c["titulo"]) if s) in nombres}
            if x["proxima"]:
                marcas[x["proxima"]["id"]] = "Sigue"
            marcas[x["cancion"]["id"]] = "Suena ahora"
            if x.get("mezcla"):
                marcas |= {x["mezcla"]["de"]["id"]: "Se va", x["mezcla"]["a"]["id"]: "Entrando"}
        self.biblioteca.marcar(marcas, self.fase == "sonando")
        self.voto.preguntar(x.get("votar"))

    def _suena(self) -> bool:
        """¿Va el cartel con la canción? Al entrenar, cuando la unión termina se muestra la pregunta."""
        e = self.estado
        return self.fase in ("sonando", "entrenando", "terminando") and bool(e.get("cancion")) and not (e.get("practica") or {}).get("espera")

    def _mostrar(self) -> None:
        """El mensaje grande cuando no hay música sonando."""
        poner = self.escenario.avisar
        if self.caido:
            seguir = f"Reiniciar y seguir con {self._nombre(self.ultimo_inicio)}" if self.ultimo_inicio else ""
            poner(*self.caida, "Reiniciar", seguir, alerta=True)
        elif self._suena():
            self.rescate = ""
        elif self.fase == "entrenando" or self.fase == "preparando" and self.preparando == "entrenar":
            p = self.estado.get("practica") or {}
            if p.get("espera") and self.estado.get("cancion"):
                poner("¿Qué tal estuvo?", "Califícala abajo y suena la siguiente. También puedes repetirla o guardarla.")
            elif p.get("agotada"):
                poner("No encontré más mezclas", "Con las canciones que hay ninguna otra pareja cumplió las reglas. Agrega más música o prueba otra vez.", alerta=True)
            else:
                poner("Armando una mezcla nueva", "Puede tardar cerca de un minuto. Suena solo el cambio entre dos canciones: escúchalo y dime qué tal.")
        elif self.rescate and self.fase != "terminando":
            poner("Vuelvo en unos segundos", f"El motor se detuvo y lo estoy abriendo otra vez. {self.rescate} sigue sonando mientras tanto.")
        elif self.fase == "cargando" and not self.canciones:
            poner("Abriendo...", "La primera vez puede tardar un poco.")
        elif not self.canciones:
            poner("Primero, tu música", "Toca Agregar música y elige una carpeta de esta PC. Si tus canciones están en carpetas por género, mejor: "
                  "así podrás empezar con Salsa, Cumbia o lo que tengas. Cuando estén listas, yo las mezclo.", "Agregar música")
        elif self.fase == "preparando":
            poner("Preparando la primera canción", "En unos segundos empieza a sonar. Después se mezcla sola.")
        elif self.fase == "cargando" and self.al_volver:
            poner("Casi listo", f"Estoy cargando el motor. Apenas termine empieza {self._nombre(self.al_volver)}.")
        elif self.fase == "cargando":
            poner("Casi listo", "Estoy cargando el motor. Mientras, elige con qué empezar.")
        elif not any(c["lista"] for c in self.canciones):
            poner("Tus canciones se están preparando", "Apenas la primera esté lista podrás empezar.")
        else:
            poner("Elige con qué empezar", "Un género o una canción. Yo elijo las que siguen y las mezclo. Puedes pedir otra cuando quieras.")
        self.mandos.poner("cargando" if self.caido else self.fase, self.estado.get("pausa", False), self.estado.get("apurado", False))
        self._que_empieza()

    def _que_empieza(self) -> None:
        i, suelta = self._inicio(), self.biblioteca.cancion() is not None
        if suelta != self.biblioteca.con_cancion:
            self.biblioteca.con_cancion = suelta
            self.biblioteca.boton()
        t = f"Empezar con {i[1]}" if i else "Empezar"
        b = self.mandos.b_empezar
        b.setText(b.fontMetrics().elidedText(t, Qt.TextElideMode.ElideRight, round(330 * self.escala)))
        b.setToolTip(t)
        if self.fase == "listo":
            b.setEnabled(bool(i) and not self.caido)

    def _nombre(self, inicio: str) -> str:
        return next((c["titulo"] for c in self.canciones if c["id"] == inicio), inicio)

    # Si el motor falla

    def _vigilar(self) -> None:
        """Cuenta segundos de esta ventana, no del reloj: si la PC duerme, no es una falla del motor."""
        if self.cerrando or self.caido or not self.motor.vivo():
            return
        self.silencio += 1
        if self.silencio > self.app["sin_respuesta_s"] * (5 if self.fase == "cargando" else 1):
            self._caer("El motor no responde", "Si la música sigue sonando, puedes esperar un poco. Si no, reinícialo.")

    def al_morir(self, codigo: int) -> None:
        if self.cerrando:
            return
        print(f"El motor terminó con código {codigo}")
        c, antes, self.caidas = self.estado.get("cancion"), self.caidas, time.monotonic()
        if c and self.fase == "sonando" and self.caidas - antes > self.app["otra_caida_s"]:
            sigue = c.get("genero") or self.ultimo_inicio     # la canción sigue sola en el proceso del sonido
            self.reiniciar(sigue)
            self.rescate = self._nombre(c["id"])
            return self._mostrar()
        self._caer("El motor se detuvo", "Tus canciones y votos están a salvo. Reinícialo para seguir.")

    def _caer(self, titulo: str, detalle: str) -> None:
        self.caido, self.fase, self.estado, self.caida = True, "cargando", {}, (titulo, detalle)
        self.cola.poner([], [], False)
        self.biblioteca.marcar({}, False)
        self._mostrar()

    def reiniciar(self, inicio: str | None = None) -> None:
        self.motor.matar()
        self.rescate = ""
        if not inicio:
            canal.tomar_sonido()   # si la canción seguía sola, se calla; con `inicio` sigue hasta que el motor nuevo suene
        self.caido, self.silencio, self.fase, self.estado, self.al_volver = False, 0, "cargando", {}, inicio
        self._quitar_errores()
        self.motor.abrir()
        self._mostrar()

    def _quitar_errores(self) -> None:
        for t in [t for t in self.avisos.tarjetas if t.tipo == "error"]:
            self.avisos.quitar(t)

    # Cierre

    def _seguro(self) -> bool:
        suena, trabajo = self.fase in ("sonando", "entrenando"), self._ocupado(None)
        m = QMessageBox(self)
        m.setWindowTitle("DJ AUTO")
        m.setText("La música está sonando." if suena else f"Hay algo sin terminar: {trabajo}.")
        m.setInformativeText(" ".join(["Si cierras, el volumen baja poco a poco y se detiene."] * suena
                                      + ["Lo que falta no se hará; lo que ya está listo se conserva."] * bool(trabajo)))
        cerrar = m.addButton("Cerrar y parar", QMessageBox.ButtonRole.AcceptRole)
        seguir = m.addButton("Seguir con la música" if suena else "Esperar", QMessageBox.ButtonRole.RejectRole)
        m.setDefaultButton(seguir)
        m.exec()
        return m.clickedButton() is cerrar

    def closeEvent(self, ev) -> None:
        if self.cerrando:
            return ev.accept()
        if self.confirmar and (self.fase == "sonando" or self._ocupado(None)) and not self._seguro():
            return ev.ignore()
        self.cerrando = True
        if self.guardar.isActive():
            self.guardar.timeout.emit()
        self.agregar.proceso.matar()
        self.mejoras.mirar.matar()
        for d in (*self.trabajos, self.ajustes, self.aprendido):
            if d:
                d.close()
        ev.accept()
        for d in self.trabajos[1:]:   # borran lo que dejaron a medias y terminan
            d.proceso.termino.connect(self._al_terminar)
            d.proceso.cerrar()
        if self._queda():
            self.motor.cerrar()   # la ventana ya no se ve; el motor baja el volumen y termina
            QTimer.singleShot(round((self.app["cierre_max_s"] + 2) * 1000), self._forzar)
        else:
            self._al_terminar()

    def _queda(self) -> bool:
        return self.motor.vivo() or any(d.proceso.vivo() for d in self.trabajos)

    def _forzar(self) -> None:
        for p in (self.motor, *(d.proceso for d in self.trabajos)):
            p.matar()

    def _al_terminar(self) -> None:
        if self.cerrando and not self._queda():
            QTimer.singleShot(0, QApplication.quit)
