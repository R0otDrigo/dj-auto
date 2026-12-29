"""Lo que suena, en grande. Es un cartel de dos tintas: la canción de ahora y la que sigue.

Mientras se mezclan, la tinta de la que entra va cubriendo a la otra: se ve de lejos cuánto falta.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.ondas import Ondas, Reloj
from dj_auto.app.ventana.textos import reloj, tecnica, titulos

REPOSO = 0.64     # parte del cartel para la canción que suena
PARTE_ONDAS = 0.38, 0.56      # del alto, para las ondas: en la pantalla normal y en el modo en vivo
MINIMO_CARTEL = 138           # si no queda esto para los nombres, no van las ondas
MINIMO_ONDAS = 70             # con menos, los nombres las tapan
CORTE = 26        # inclinación del borde entre las dos tintas
MARGEN = 24
FUNDIDO_S = 0.35  # lo que tarda en cambiar un texto por otro
VUELVE_S = 0.6    # terminada la mezcla, lo que tarda en asomar la que sigue
GUARDA = 24       # imágenes de texto que se conservan


def suave(a: float) -> float:
    """De 0 a 1 frenando al llegar."""
    a = min(1.0, max(0.0, a))
    return 1 - (1 - a) ** 3


def arranque(a: float, p: float = 0.07) -> float:
    """Igual que `a`, pero parte y se detiene de a poco: el borde no arranca de golpe."""
    a = min(1.0, max(0.0, a))
    if a > 0.5:
        return 1 - arranque(1 - a, p)
    return a * a / (2 * p * (1 - p)) if a < p else (a - p / 2) / (1 - p)


class Avance:
    """Cuánto va de la mezcla, de 0 a 1. El motor no dice cuánto dura: se saca de lo que avanzó entre dos estados."""

    def __init__(self, desde: float | None = None):
        self.r, self.primero, self.v, self.cierre = Reloj(salta=False, desde=desde), None, 1 / 14, None

    def poner(self, avance: float, t: float, musica: float | None = None, quieto: bool = False) -> None:
        """`musica`: por dónde va la canción. Es mejor medida que la hora de llegada, que puede ser tarde."""
        va = t if musica is None else musica
        if self.primero is None or va < self.primero[1]:
            self.primero = avance, va
        elif avance - self.primero[0] > 0.01 and va - self.primero[1] > 0.15:
            self.v = (avance - self.primero[0]) / (va - self.primero[1])
        elif va - self.primero[1] > 1:      # la música corre y la mezcla no
            self.v = 0.0
        self.r.poner(avance, max(self.v, 1e-6), t, quieto)

    def ahora(self, t: float) -> float:
        a = min(1.0, max(0.0, self.r.ahora(t)))
        if self.cierre:
            t0, a0 = self.cierre
            a = a0 + (1 - a0) * suave((t - t0) / (0.15 + 0.5 * (1 - a0)))
        return 1.0 if a > 0.9995 else a

    def cerrar(self, t: float) -> None:
        """La mezcla ya terminó: el borde llega al final sin saltar."""
        self.cierre = self.cierre or (t, self.ahora(t))


class Cartel(QWidget):
    """Un solo reloj de cuadros mueve el cartel y las ondas. Los textos se guardan en imagen: en cada cuadro solo se corren de lugar."""

    def __init__(self):
        super().__init__()
        self.e, self.tintas, self.escala = {}, {}, 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.cuadro = QTimer(self, interval=16)
        self.cuadro.setTimerType(Qt.TimerType.PreciseTimer)
        self.cuadro.timeout.connect(self._cuadro)
        self.ondas, self.hay_ondas = Ondas(self, self.cuadro), False
        self.capas: dict[tuple, QPixmap] = {}
        self.pinta_ms = 0.0
        self.olvidar()

    def olvidar(self) -> None:
        """Se empieza de cero: lo próximo aparece sin animar desde lo anterior."""
        self.vista: dict = {}               # el estado que se está mostrando; va detrás de `e` mientras la mezcla termina de cerrar
        self.clave: tuple | None = None
        self.pendiente: dict | None = None
        self.van, self.faltan, self.avance = Reloj(), Reloj(), Avance()
        self.antes: tuple | None = None     # (imagen de lo anterior, desde cuándo se funde)
        self.vuelve: float | None = None    # desde cuándo vuelve el borde a su lugar
        self.dicho: tuple | None = None

    # Tamaño

    def acomodar(self) -> None:
        """Las ondas van dentro del cartel, abajo: al aparecer no mueven lo que alguien está por tocar."""
        H = self.height()
        alto = min(round(H * PARTE_ONDAS[self.ondas.grande]), H - MINIMO_CARTEL - 6)
        va = self.hay_ondas and alto >= MINIMO_ONDAS
        if va:
            self.ondas.setGeometry(0, H - alto, self.width(), alto)
        if va == self.ondas.isHidden():
            self.ondas.setVisible(va)
            self.update()

    def _alto(self) -> int:
        return self.height() if self.ondas.isHidden() else self.ondas.y() - 6

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.capas.clear()
        self.antes = None
        self.acomodar()

    # Lo que llega

    def llevar(self, estado: dict) -> None:
        """Lo que dice el motor sobre dónde va cada canción."""
        self.hay_ondas = self.ondas.poner(estado)
        self.acomodar()
        self._andar()

    @staticmethod
    def _clave(e: dict) -> tuple | None:
        m, c = e.get("mezcla"), e.get("cancion")
        if not c:
            return None
        a, b = (m["de"], m["a"]) if m else (c, e.get("proxima") or {})
        return a.get("id"), b.get("id"), bool(m)

    def poner(self, estado: dict, t: float | None = None) -> None:
        t = time.monotonic() if t is None else t
        self.e = dict(estado)
        c, p = estado.get("cancion") or {}, estado.get("proxima") or {}
        # Para quien usa lector de pantalla
        self.setAccessibleName(f"Suena {' - '.join(filter(None, titulos(c.get('nombre', ''))))}"
                               + (f". Sigue {titulos(p['nombre'])[1]} en {reloj(p['faltan'])}" if p else ""))
        clave, antes = self._clave(estado), self.clave
        if antes and antes[2] and clave and not clave[2] and clave[0] == antes[1] and self.isVisible() and self.avance.ahora(t) < 1:
            self.avance.cerrar(t)           # el borde termina su recorrido y recién ahí cambia el cartel
            self.pendiente = estado
        else:
            self.pendiente = None
            self._mostrar(estado, t)
        self._andar()

    def _mostrar(self, e: dict, t: float) -> None:
        clave, antes = self._clave(e), self.clave
        if clave != antes:
            if clave and antes and self.isVisible():
                self.antes = self._foto(t), t
            self.vuelve = t if clave and antes and antes[2] and not clave[2] and clave[0] == antes[1] else None
            if not antes or not clave or clave[0] != antes[0]:
                self.van = Reloj()
            if not antes or not clave or clave[1] != antes[1] or clave[2] != antes[2]:
                self.faltan = Reloj()
            if clave and clave[2]:
                self.avance = Avance(0.0 if antes and self.isVisible() else None)
            self.clave = clave
        self.vista, quieto = e, bool(e.get("pausa"))
        if not clave:
            return self.update()
        m, p = e.get("mezcla"), e.get("proxima")
        self.van.poner(e.get("posicion", 0.0), 1.0, t, quieto)
        if m:
            sale = next((x for x in e.get("platos") or [] if x.get("papel") == "sale"), None)
            musica = sale["posicion"] / sale["velocidad"] if sale and sale.get("velocidad") else None
            self.avance.poner(m["avance"], t, musica, quieto)
        elif p:
            self.faltan.poner(-p["faltan"], 1.0, t, quieto)
        self.update()

    # El reloj de la pantalla

    def _andar(self) -> None:
        """Solo corre si hay algo que mover: en pausa no gasta."""
        anima = self.antes or self.vuelve is not None or self.pendiente
        mueve = self.isVisible() and bool(self.clave) and bool(anima or not self.vista.get("pausa"))
        if mueve and not self.cuadro.isActive():
            self.cuadro.start(self._cada())
        elif not mueve:
            self.cuadro.stop()

    def _cada(self) -> int:
        """Milisegundos entre cuadros: los de la pantalla, sin gastar en dibujar más de la mitad del tiempo. La música también usa esta PC."""
        hz = self.screen().refreshRate() if self.screen() else 60
        return int(max(1000 / max(30.0, hz or 60), min(16.0, 2 * (self.pinta_ms + self.ondas.pinta_ms))))

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self._andar()

    def hideEvent(self, ev) -> None:
        super().hideEvent(ev)
        self.cuadro.stop()
        if self.pendiente:
            self._mostrar(self.pendiente, time.monotonic())
        self.pendiente = self.antes = self.vuelve = None

    def _cuadro(self) -> None:
        t = time.monotonic()
        if self.pendiente and self.avance.ahora(t) >= 1:
            e, self.pendiente = self.pendiente, None
            self._mostrar(e, t)
        if self.antes and t - self.antes[1] >= FUNDIDO_S:
            self.antes = None
            self.update()
        if self.vuelve is not None and t - self.vuelve >= VUELVE_S:
            self.vuelve = None
            self.update()
        e = self.e
        if self.vista is not self.pendiente and "posicion" in e and not self.pendiente:
            e["posicion"] = self._posicion(t)
        mezcla = self.vista.get("mezcla")
        dicho = int(self._posicion(t)), round(self._posicion(t) * self.width() / max(1.0, self.vista.get("duracion") or 1)), int(self._faltan(t))
        if self.antes or self.vuelve is not None or mezcla or dicho != self.dicho:      # en reposo solo cambian los segundos
            self.dicho = dicho
            self.update(0, 0, self.width(), self._alto())
        if self.ondas.mueve:
            self.ondas.adelantar()
            self.ondas.update()
        self._andar()
        if self.cuadro.isActive() and abs(self.cuadro.interval() - self._cada()) > 1:
            self.cuadro.setInterval(self._cada())

    def _posicion(self, t: float) -> float:
        return min(self.vista.get("duracion") or float("inf"), max(0.0, self.van.ahora(t)))

    def _faltan(self, t: float) -> float:
        return max(0.0, -self.faltan.ahora(t))

    # Dibujo

    def _tinta(self, c: dict | None) -> QColor:
        return QColor(self.tintas.get((c or {}).get("genero", ""), es.CREMA))

    def _foto(self, t: float) -> QPixmap:
        """Lo que se ve en este momento, para fundirlo con lo nuevo."""
        k = self.devicePixelRatioF()
        r = QPixmap(max(1, round(self.width() * k)), max(1, round(self._alto() * k)))
        r.setDevicePixelRatio(k)
        r.fill(QColor(es.FONDO))
        d = QPainter(r)
        d.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self._escena(d, self.width(), self._alto(), t)
        d.end()
        return r

    def _capa(self, clave: tuple, ancho: float, alto: float, como) -> QPixmap:
        """Un texto ya dibujado. `como(pintor)` lo dibuja una sola vez."""
        k = self.devicePixelRatioF()
        clave = *clave, round(ancho), round(alto), self.escala, k
        if (r := self.capas.pop(clave, None)) is None:
            r = QPixmap(max(1, round(ancho * k)), max(1, round(alto * k)))
            r.setDevicePixelRatio(k)
            r.fill(Qt.GlobalColor.transparent)
            d = QPainter(r)
            d.setRenderHint(QPainter.RenderHint.Antialiasing)
            como(d)
            d.end()
        self.capas[clave] = r        # la última usada queda al final
        while len(self.capas) > GUARDA:
            del self.capas[next(iter(self.capas))]
        return r

    def paintEvent(self, _) -> None:
        t0, t = time.perf_counter(), time.monotonic()
        W, H = self.width(), self._alto()
        d = QPainter(self)
        d.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        d.fillRect(QRectF(0, H, W, self.height() - H), QColor(es.FONDO))
        if not self.clave:
            d.fillRect(self.rect(), QColor(es.FONDO))
            return
        self._escena(d, W, H, t)
        if self.antes:
            queda = 1 - suave((t - self.antes[1]) / FUNDIDO_S)
            if queda > 0.01:
                d.setOpacity(queda)
                d.drawPixmap(QPointF(0, 0), self.antes[0])
                d.setOpacity(1)
        if self.vista.get("pausa"):
            self._pausa(d, W, H)
        for x, y, a, b in ((0, 0, 1, 1), (W, 0, -1, 1), (0, H, 1, -1), (W, H, -1, -1)):     # esquinas redondas
            p = QPainterPath(QPointF(x, y))
            p.lineTo(x + 8 * a, y)
            p.quadTo(x, y, x, y + 8 * b)
            p.closeSubpath()
            d.fillPath(p, QColor(es.FONDO))
        d.end()
        self.pinta_ms += 0.1 * (1000 * (time.perf_counter() - t0) - self.pinta_ms)

    def _borde(self, W: float, t: float) -> tuple[float, float]:
        """Dónde cruza el borde la mitad del alto, y cuánto avanzó la mezcla."""
        avance = arranque(self.avance.ahora(t)) if self.vista.get("mezcla") else 0.0
        x = W * REPOSO * (1 - avance) - CORTE * avance      # al final el borde inclinado también tiene que salir
        if self.vuelve is not None:
            x += (W * (1 - REPOSO) + CORTE) * (1 - suave((t - self.vuelve) / VUELVE_S))
        return x, avance

    def _escena(self, d: QPainter, W: float, H: float, t: float) -> None:
        e = self.vista
        mezcla, proxima = e.get("mezcla"), e.get("proxima")
        izquierda, derecha = (mezcla["de"], mezcla["a"]) if mezcla else (e["cancion"], proxima)
        (x, avance), dx = self._borde(W, t), CORTE / 2
        tinta_a, tinta_b = self._tinta(izquierda), self._tinta(derecha) if derecha else QColor(es.PANEL)
        if tinta_a == tinta_b:   # mismo género: la que sigue empieza más clara y toma su color al entrar
            tinta_b = es.mezclar_tintas(es.PAPEL, tinta_b.name(), 0.42 + 0.58 * avance)
        # El corte no necesita bordes suaves: la línea gruesa de encima los tapa
        lado = lambda *p: QRegion(QPolygonF([QPointF(*q) for q in p]).toPolygon())
        d.save()
        if x + dx > 0:
            d.setClipRegion(lado((0, 0), (x + dx, 0), (x - dx, H), (0, H)))
            d.fillRect(QRectF(0, 0, W, H), tinta_a)
            self._ahora(d, W * REPOSO, H, izquierda, e, bool(mezcla), t)
        if x - dx < W:
            d.setClipRegion(lado((x + dx, 0), (W, 0), (W, H), (x - dx, H)))
            d.fillRect(QRectF(0, 0, W, H), tinta_b)
            if mezcla:
                self._entra(d, x + dx, W, H, derecha, mezcla, avance)
            else:
                self._sigue(d, x + dx, W, H, derecha, e, t)
        d.restore()
        d.setPen(QPen(QColor(es.FONDO), 7))
        d.drawLine(QPointF(x + dx, 0), QPointF(x - dx, H))

    def _pausa(self, d, W: float, H: float) -> None:
        d.fillRect(QRectF(0, 0, W, H), QColor(19, 18, 16, 150))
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
        d.drawText(r, lado | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine | Qt.TextFlag.TextDontClip, s)

    def _titulo(self, d, r: QRectF, s: str, maximo: int, minimo: int) -> float:
        """Dibuja desde arriba y devuelve dónde termina."""
        f, lineas = es.encajar(s, int(r.width()), int(r.height()), maximo, minimo)
        y = r.top()
        for x in lineas:
            self._linea(d, QRectF(r.left(), y, r.width() + 4, f.pixelSize() * 1.02), x, f)
            y += f.pixelSize() * 1.02
        return y

    def _grande(self, W: float, H: float, c: dict) -> tuple[QPixmap, float]:
        """El nombre en grande. Es la misma imagen al entrar, al sonar y al irse: así no salta de tamaño."""
        k, (artista, titulo) = self.escala, titulos(c.get("nombre", ""))
        ancho, arriba = W - 2 * MARGEN - CORTE / 2, 18 + 24 * k
        alto = max(24.0, H - arriba - 40 * k - 4)
        letra = es.texto(round(max(13.0, min(27, H * 0.115)) * k))
        de_artista = letra.pixelSize() * 1.35 if artista else 0

        def dibujar(d):
            y = self._titulo(d, QRectF(0, 0, ancho, alto - de_artista - 2), titulo, round(min(104, H * 0.42)), round(min(26 * k, max(16.0, alto - de_artista - 4))))
            if artista:
                s = QFontMetricsF(letra).elidedText(artista, Qt.TextElideMode.ElideRight, ancho)
                self._linea(d, QRectF(0, y + 2, ancho, de_artista), s, letra)

        return self._capa(("grande", artista, titulo), ancho + 6, alto, dibujar), ancho

    def _rotulo(self, d, x: float, ancho: float, s: str, color=es.NEGRO) -> None:
        f = es.texto(round(16 * self.escala), True)
        d.drawPixmap(QPointF(x, 14), self._capa(("rotulo", s, color), ancho, 24 * self.escala, lambda q: self._linea(
            q, QRectF(0, 0, ancho, 24 * self.escala), QFontMetricsF(f).elidedText(s, Qt.TextElideMode.ElideRight, ancho), f, color)))

    def _ahora(self, d, W: float, H: float, c: dict, e: dict, mezclando: bool, t: float) -> None:
        k = self.escala
        imagen, ancho = self._grande(W, H, c)
        genero, tinta = c.get("genero", ""), self._tinta(c).name()
        f = es.texto(round(16 * k), True)
        w = min(ancho * 0.6, QFontMetricsF(f).horizontalAdvance(genero) + 20) if genero else 0
        self._rotulo(d, MARGEN, ancho - w - 8, "Se va" if mezclando else "Suena ahora")
        if genero:
            def ficha(q):
                q.setPen(Qt.PenStyle.NoPen)
                q.setBrush(QColor(es.NEGRO))
                q.drawRoundedRect(QRectF(0, 0, w, 26 * k), 4, 4)
                self._linea(q, QRectF(0, 0, w, 26 * k), QFontMetricsF(f).elidedText(genero, Qt.TextElideMode.ElideRight, w - 12), f, tinta, centro=True)

            d.drawPixmap(QPointF(MARGEN + ancho - w, 13), self._capa(("genero", genero, tinta), w, 26 * k, ficha))
        d.drawPixmap(QPointF(MARGEN, 18 + 24 * k), imagen)
        if mezclando or not e.get("duracion"):
            return
        # Avance de la canción
        f = es.texto(round(17 * k), True)
        m, yb, va = QFontMetricsF(f), H - 14 - 12 * k, self._posicion(t)
        total = reloj(e["duracion"])
        w1, w2 = m.horizontalAdvance("00:00") + 8, m.horizontalAdvance(total) + 12
        self._linea(d, QRectF(MARGEN, yb - 14 * k, w1, 28 * k), reloj(va), f)
        self._linea(d, QRectF(MARGEN + ancho - w2, yb - 14 * k, w2, 28 * k), total, f, derecha=True)
        riel = QRectF(MARGEN + w1, yb - 5, ancho - w1 - w2, 10)
        d.setPen(Qt.PenStyle.NoPen)
        d.setBrush(QColor(20, 17, 11, 60))
        d.drawRoundedRect(riel, 5, 5)
        d.setBrush(QColor(es.NEGRO))
        d.drawRoundedRect(QRectF(riel.left(), riel.top(), max(10.0, riel.width() * min(1.0, va / e["duracion"])), 10), 5, 5)

    def _como(self, m: QFontMetricsF, como: str, ancho: float, caben: int) -> list[str]:
        """La explicación del cambio, en las líneas que haya."""
        partes, linea = [], ""
        for p in f"Cambio: {como}".split() if como else []:
            if m.horizontalAdvance(f"{linea} {p}") > ancho and linea:
                partes.append(linea)
                linea = p
            else:
                linea = f"{linea} {p}".strip()
        partes = partes + [linea] if linea else []
        if len(partes) > caben:
            partes = [*partes[: max(0, caben - 1)], *([m.elidedText(" ".join(partes[max(0, caben - 1):]), Qt.TextElideMode.ElideRight, ancho)] if caben else [])]
        return partes

    def _entra(self, d, x: float, W: float, H: float, c: dict, mezcla: dict, avance: float) -> None:
        """La que entra crece con su lugar hasta quedar igual que cuando suene sola."""
        k = self.escala
        imagen, ancho = self._grande(W * REPOSO, H, c)
        x += MARGEN + CORTE / 2 * avance
        poco = W * (1 - REPOSO) - CORTE / 2 - 2 * MARGEN          # el lugar que tiene al empezar
        cabe = max(poco, W - x - MARGEN)
        parte = min(1.0, cabe / ancho)
        self._rotulo(d, x, poco, "Entra mezclándose")
        alto = imagen.height() / imagen.devicePixelRatio()
        d.drawPixmap(QRectF(x, 18 + 24 * k, (ancho + 6) * parte, alto * parte), imagen, QRectF(imagen.rect()))
        chica = es.texto(round(15 * k))
        partes = self._como(QFontMetricsF(chica), tecnica(mezcla.get("tecnica", "")), poco, 1)
        if partes and H - 18 - 24 * k - 40 * k > 40:
            d.drawPixmap(QPointF(x, H - 12 - 20 * k), self._capa(("como", *partes), poco, 20 * k, lambda q: self._linea(q, QRectF(0, 0, poco, 20 * k), partes[0], chica)))

    def _sigue(self, d, x: float, W: float, H: float, c: dict | None, e: dict, t: float) -> None:
        k = self.escala
        x, ancho = x + MARGEN, max(40.0, W * (1 - REPOSO) - CORTE / 2 - 2 * MARGEN)
        if not c:
            self._rotulo(d, x, ancho, "Después", es.TENUE)
            dice = "Buscando la mejor mezcla" if e.get("calculando") else "Ya elijo la siguiente"

            def espera(q):
                fuente, lineas = es.encajar(dice, int(ancho), int(H - 90), round(34 * k), round(20 * k), 3)
                for n, s in enumerate(lineas):
                    self._linea(q, QRectF(0, n * fuente.pixelSize() * 1.1, ancho, fuente.pixelSize() * 1.1), s, fuente, es.PAPEL)

            return d.drawPixmap(QPointF(x, 16 + 26 * k), self._capa(("espera", dice), ancho, H - 16 - 26 * k, espera))
        self._rotulo(d, x, ancho, "Un pedido entra en" if c.get("pedido") else "Sigue en")
        grande = es.cartel(round(min(76, H * 0.31)))
        y = 14 + 24 * k
        self._linea(d, QRectF(x, y + 2, ancho, grande.pixelSize() * 1.02), reloj(self._faltan(t)), grande)
        y += grande.pixelSize() * 1.02 + 4
        (artista, titulo), como, alto = titulos(c.get("nombre", "")), tecnica(c.get("tecnica", "")), H - y

        def dibujar(q):
            # La explicación va abajo; con poco espacio, primero la canción
            chica = es.texto(round(15 * k))
            de_artista = 24 * k if artista else 0
            caben = max(0, min(2, int((alto - 14 - 19 * k * 1.02 - de_artista) / (20 * k))))
            partes = self._como(QFontMetricsF(chica), como, ancho, caben)
            pie = len(partes) * 20 * k + 12
            fin = self._titulo(q, QRectF(0, 0, ancho, max(20.0, alto - pie - de_artista - 4)), titulo, round(min(40, H * 0.17) * k), round(19 * k))
            if artista and fin + de_artista <= alto:
                self._linea(q, QRectF(0, fin, ancho, de_artista), QFontMetricsF(chica).elidedText(artista, Qt.TextElideMode.ElideRight, ancho), chica)
            for n, s in enumerate(partes):
                self._linea(q, QRectF(0, alto - pie + n * 20 * k, ancho, 20 * k), s, chica)

        d.drawPixmap(QPointF(x, y), self._capa(("sigue", artista, titulo, como), ancho, alto, dibujar))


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
        self.titulo.setStyleSheet(f"font-family: '{es.letra_cartel()}'; font-size: {round(44 * self.escala)}px; font-weight: 700; color: {es.NARANJA if alerta else es.PAPEL};")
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
        self.mensaje.escala = self.cartel.escala = self.cartel.ondas.escala = escala
        if self.mensaje.que:
            self.mensaje.poner(*self.mensaje.que)
        self.cartel.capas.clear()
        self.cartel.update()

    def avisar(self, *que, **como) -> None:
        self.mensaje.poner(*que, **como)
        self.setCurrentWidget(self.mensaje)

    def sonar(self, estado: dict) -> None:
        if self.currentWidget() is not self.cartel:
            self.cartel.olvidar()
        self.cartel.poner(estado)
        self.setCurrentWidget(self.cartel)
