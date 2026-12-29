"""Las ondas de las dos canciones, una sobre otra, corriendo bajo una aguja fija.

El motor cuenta dónde va cada una pocas veces por segundo; entre medio, un reloj las sigue moviendo parejo. Cada canción se dibuja
una sola vez, en imágenes por tramos: cada cuadro solo las corre de lugar.
"""

from __future__ import annotations

import base64
import math
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

from dj_auto.app.ventana import estilo as es
from dj_auto.app.ventana.textos import corto

# De adentro hacia afuera: así se apilan
CAPAS = (("bajo", "Bajo", es.CELESTE), ("bateria", "Batería", es.CREMA), ("melodia", "Melodía", es.AMARILLO), ("voz", "Voz", es.ROSA))
ALTO = 128            # filas de cada imagen; al pintar se ajusta al alto que haya
TRAMO = 1024          # columnas por imagen
SALTO_S = 0.6         # el motor va más adelante que esto: la canción cambió de lugar
ATRASO_S = 1.5        # y más atrás que esto tampoco es un estado atrasado
MEMORIA_S = 2.5       # cuánto pesa cada estado
APARECE_S = 0.45      # una onda recién llegada no salta a la vista
SIN_NOTICIAS_S = 8.0  # sin estados nuevos por más tiempo, las ondas esperan
RECUERDA = 6          # canciones con su dibujo guardado


class Reloj:
    """Dónde va algo ahora, entre un estado del motor y el siguiente. Avanza parejo y nunca retrocede porque un estado llegó tarde.

    Un estado atrasado cuenta un lugar por el que ya se pasó. Por eso, de los últimos, manda el que va más adelante.
    """

    def __init__(self, salta: bool = True, desde: float | None = None):
        self.salta, self.pos, self.velocidad, self.error, self.tarda = salta, desde or 0.0, 0.0, 0.0, 1.0
        self.cuando: float | None = None
        self.nuevo, self.vistos = desde is None, []

    def ahora(self, t: float) -> float:
        if self.cuando is None:
            return self.pos
        va = min(SIN_NOTICIAS_S, max(0.0, t - self.cuando))
        return self.pos + self.velocidad * va + self.error * (1 - math.exp(-va / self.tarda))

    def poner(self, posicion: float, velocidad: float, t: float, quieto: bool = False) -> None:
        va, v = self.ahora(t), max(0.0, velocidad)
        error, salto = 0.0, self.nuevo
        if quieto:
            salto, self.vistos, v = salto or self.salta and abs(posicion - va) > ATRASO_S * max(v, 0.1), [], 0.0
        elif v <= 0:
            salto = salto or abs(posicion - va) > 0.05
        else:
            self.vistos = [x for x in self.vistos if t - x[0] < MEMORIA_S] + [(t, posicion)]
            error = max(p + v * (t - cuando) for cuando, p in self.vistos) - va
            lejos = SALTO_S if self.velocidad else ATRASO_S      # la que esperaba quieta arranca de a poco, aunque el aviso tarde
            salto = salto or self.salta and (error > lejos * v or posicion - va < -ATRASO_S * v)
        if salto:
            va, error, self.vistos = posicion, 0.0, [(t, posicion)] if v else []
        self.pos, self.cuando, self.velocidad, self.error, self.nuevo = va, t, v, error, False
        # Corrige sin que se note: a lo sumo va a la mitad o a vez y media de su velocidad
        self.tarda = max(0.6, abs(error) / (0.5 * v)) if v and (error < 0 or self.salta) else 0.6


class Dibujo:
    """Una canción ya dibujada: sus tramos, la vista completa y sus unos."""

    def __init__(self, x: dict):
        self.paso, self.unos = float(x.get("paso_s") or 0), np.asarray(x.get("unos") or [], float)
        self.n = int(x.get("n") or 0) if self.paso > 0 else 0
        self.tramos: list[QPixmap | None] = []      # cada uno se dibuja cuando hace falta: todos juntos trabarían la pantalla
        self.chica: tuple = (None, None)
        if not self.n:
            return
        capas = [np.frombuffer(base64.b64decode(x["capas"].get(k, "")), np.uint8)[: self.n].astype(np.float32) for k, _, _ in CAPAS]
        self.capas = np.stack([np.pad(c, (0, self.n - len(c))) for c in capas]) / 255
        tope = float(np.percentile(self.capas.sum(0), 99.5)) or 1.0
        self.capas = np.minimum(1.0, np.cumsum(self.capas, 0) / tope)         # el borde de afuera de cada capa
        self.tramos = [None] * math.ceil(self.n / TRAMO)

    def tramo(self, k: int) -> QPixmap:
        if self.tramos[k] is None:
            self.tramos[k] = self._imagen(self.capas[:, k * TRAMO: (k + 1) * TRAMO], ALTO)
        return self.tramos[k]

    def adelantar(self, segundo: float) -> bool:
        """Dibuja el tramo que está por aparecer. Uno por vez; devuelve si hizo algo."""
        k = int(max(0.0, segundo) / (TRAMO * self.paso)) if self.n else 0
        falta = next((i for i in range(k, min(k + 3, len(self.tramos))) if self.tramos[i] is None), None)
        if falta is not None:
            self.tramo(falta)
        return falta is not None

    @staticmethod
    def _imagen(bordes: np.ndarray, alto: int) -> QPixmap:
        lejos = np.abs(np.arange(alto) - (alto - 1) / 2)[:, None] / (alto / 2)
        r = np.zeros((alto, bordes.shape[1], 4), np.uint8)
        for borde, (_, _, tinta) in reversed(list(zip(bordes, CAPAS))):
            c = QColor(tinta)
            r[np.broadcast_to(lejos <= borde + 1 / alto, r.shape[:2])] = c.blue(), c.green(), c.red(), 255
        return QPixmap.fromImage(QImage(r.tobytes(), r.shape[1], alto, 4 * r.shape[1], QImage.Format.Format_ARGB32).copy())

    def entera(self, ancho: int, alto: int) -> QPixmap:
        """La canción completa en poco espacio. Se dibuja otra vez solo si cambia el tamaño."""
        if self.chica[0] != (ancho, alto):
            en = np.linspace(0, self.n, ancho, endpoint=False).astype(int)
            medio = np.add.reduceat(self.capas, en, axis=1) / np.maximum(1, np.diff(en, append=self.n))
            self.chica = (ancho, alto), self._imagen(np.minimum(1, medio * 1.15), alto)
        return self.chica[1]


class Ondas(QWidget):
    def __init__(self, padre=None, cuadro: QTimer | None = None):
        """`cuadro`: el reloj de la pantalla. Lo lleva el cartel: uno solo mueve todo."""
        super().__init__(padre)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAccessibleName("Ondas de las canciones")
        self.tintas, self.escala, self.grande = {}, 1.0, False
        self.carriles: list[dict | None] = [None, None]     # cada canción conserva su lugar mientras suena
        self.relojes = [Reloj(), Reloj()]
        self.dibujos: dict[str, Dibujo] = {}
        self.pedidas: set[str] = set()
        self.cambio = None          # (carril, segundo de la canción) donde empezará el cambio
        self.pausa, self.pinta_ms = False, 0.0
        self.cuadro = cuadro
        self.anchos, self.llego, self.visto = [1.0, 1.0], {}, 0.0      # velocidad con la que se dibuja, cuándo llegó cada onda y el cuadro anterior
        self.hide()

    # Lo que llega

    def poner(self, e: dict, t: float | None = None) -> bool:
        """Devuelve si hay algo que mostrar."""
        t = time.monotonic() if t is None else t
        platos = (e.get("platos") or [])[:2]
        ids = [p["id"] for p in platos]
        for k, c in enumerate(self.carriles):
            if c and c["id"] not in ids:
                self.carriles[k] = None
        for p in platos:
            k = next((k for k, c in enumerate(self.carriles) if c and c["id"] == p["id"]), None)
            if k is None:
                k = next(k for k, c in enumerate(self.carriles) if c is None)
                self.relojes[k], self.anchos[k] = Reloj(), p["velocidad"] or 1.0
            self.carriles[k] = p
        self.pausa = bool(e.get("pausa"))
        self.cambio = None
        for k, p in enumerate(self.carriles):
            if p:
                self.relojes[k].poner(p["posicion"], p["velocidad"], t, self.pausa and p["papel"] != "sigue")
                if p["papel"] == "suena" and e.get("proxima"):
                    self.cambio = k, p["posicion"] + e["proxima"]["faltan"] * (p["velocidad"] or 1.0)
        self.update()
        return bool(platos)

    @property
    def mueve(self) -> bool:
        return not self.isHidden() and not self.pausa and any(p and p["velocidad"] > 0 for p in self.carriles)

    def adelantar(self) -> None:
        """Lo que se puede dibujar antes de que haga falta, de a poco."""
        t = time.monotonic()
        any((d := self.dibujos.get(p["id"])) and d.adelantar(self.relojes[k].ahora(t)) for k, p in enumerate(self.carriles) if p)

    def faltan(self) -> list[str]:
        """Canciones cuya onda hay que pedir. Cada una sale una sola vez."""
        r = [p["id"] for p in self.carriles if p and p["id"] not in self.dibujos and p["id"] not in self.pedidas]
        self.pedidas.update(r)
        return r

    def recibir(self, x: dict) -> None:
        try:
            d = Dibujo(x)
        except (ValueError, KeyError, TypeError):      # datos rotos: se queda sin dibujo, la música sigue
            d = Dibujo({})
        self.pedidas.discard(x.get("id"))
        self.dibujos[x.get("id")], self.llego[x.get("id")] = d, time.monotonic()
        usadas = {p["id"] for p in self.carriles if p}
        for k in [k for k in self.dibujos if k not in usadas][: max(0, len(self.dibujos) - RECUERDA)]:
            del self.dibujos[k]
            self.llego.pop(k, None)
        self.update()

    def olvidar(self) -> None:
        """Motor nuevo: lo que se pidió al anterior ya no llegará."""
        self.pedidas.clear()

    # Dibujo

    @property
    def amplia(self) -> bool:
        """Con la lista abierta queda poco alto también en vivo: letra chica y sin leyenda."""
        return self.grande and self.height() >= 150

    def paintEvent(self, _) -> None:
        t0 = time.perf_counter()
        d, W, H = QPainter(self), self.width(), self.height()
        d.fillRect(self.rect(), QColor(es.FONDO))
        d.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        ahora, hueco = time.monotonic(), 4
        pie = round(24 * self.escala) if self.amplia else 0
        alto = (H - hueco - pie) / 2
        aguja, pasa, self.visto = round(W / 2), min(0.1, ahora - self.visto), ahora
        for k, p in enumerate(self.carriles):
            if p and p["velocidad"] > 0:      # el tempo puede cambiar durante la mezcla: el ancho lo sigue sin saltar
                self.anchos[k] += (p["velocidad"] - self.anchos[k]) * (1 - math.exp(-pasa / 0.4))
        for k, p in enumerate(self.carriles):
            self._carril(d, QRectF(0, k * (alto + hueco), W, alto), k, p, ahora, aguja)
        d.setPen(Qt.PenStyle.NoPen)
        d.setBrush(QColor(es.PAPEL))
        d.drawRect(QRectF(aguja - 1.5, 0, 3, H - pie))
        for y, s in ((0, 1), (H - pie, -1)):
            d.drawPolygon(QPolygonF([QPointF(aguja - 7, y), QPointF(aguja + 7, y), QPointF(aguja, y + 9 * s)]))
        if pie:
            self._leyenda(d, QRectF(0, H - pie, W, pie))
        d.end()
        self.pinta_ms += 0.1 * (1000 * (time.perf_counter() - t0) - self.pinta_ms)

    def _carril(self, d: QPainter, r: QRectF, k: int, p: dict | None, ahora: float, aguja: float) -> None:
        borde = QPainterPath()
        borde.addRoundedRect(r, 6, 6)
        d.fillPath(borde, QColor(es.PANEL))
        if not p:
            if self.amplia:
                d.setFont(es.texto(round(16 * self.escala)))
                d.setPen(QColor(es.TENUE))
                d.drawText(r.adjusted(20, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Aquí aparece la siguiente")
            return
        d.save()
        d.setClipRect(r)
        tinta = QColor(self.tintas.get(p.get("genero", ""), es.CREMA))
        dib, pos = self.dibujos.get(p["id"]), self.relojes[k].ahora(ahora)
        mini = max(9.0, r.height() * 0.17)
        onda = QRectF(r.left(), r.top() + 2, r.width(), r.height() - mini - 5)
        velocidad = self.anchos[k]
        # Segundos de sala, no de canción: con los tempos igualados, los unos de las dos caen en la misma línea
        por_s = max(60.0, r.width() / (14 if self.amplia else 12)) / velocidad
        x = lambda s: aguja + (s - pos) * por_s
        if dib and dib.n:
            ancho = TRAMO * dib.paso * por_s
            desde = max(0, int((pos - aguja / por_s) / (TRAMO * dib.paso)))
            for n in range(desde, len(dib.tramos)):
                x0 = x(n * TRAMO * dib.paso)
                if x0 > r.right():
                    break
                img = dib.tramo(n)
                # Solo lo que se ve: estirar lo de afuera también cuesta
                c0 = max(0, int((r.left() - x0) / ancho * TRAMO) - 1)
                c1 = min(img.width(), int((r.right() - x0) / ancho * TRAMO) + 2)
                if c1 > c0:
                    d.drawPixmap(QRectF(x0 + c0 / TRAMO * ancho, onda.top(), (c1 - c0) / TRAMO * ancho, onda.height()), img, QRectF(c0, 0, c1 - c0, ALTO))
            a, b = np.searchsorted(dib.unos, [pos - aguja / por_s, pos + (r.width() - aguja) / por_s])
            d.setPen(QPen(QColor(247, 241, 227, 120), 1.5))
            for u in dib.unos[a:b]:
                d.drawLine(QPointF(x(u), onda.top()), QPointF(x(u), onda.bottom()))
            d.fillRect(QRectF(r.left(), onda.top(), aguja - r.left(), onda.height()), QColor(19, 18, 16, 105))     # lo que ya pasó
            if (falta := 1 - (ahora - self.llego.get(p["id"], 0)) / APARECE_S) > 0:
                tapa = QColor(es.PANEL)
                tapa.setAlphaF(falta)
                d.fillRect(onda, tapa)
        else:
            # Sin onda todavía, una regla que corre igual: marca los segundos, sin inventar una forma
            y, alto, cada = onda.center().y(), min(26.0, onda.height() * 0.3), 0.5
            d.fillRect(QRectF(r.left(), y - 1, r.width(), 2), QColor(es.LINEA))
            for n in range(max(0, math.ceil((pos - aguja / por_s) / cada)), int((pos + (r.width() - aguja) / por_s) / cada) + 1):
                h = alto if n % 4 == 0 else alto * 0.45
                d.fillRect(QRectF(x(n * cada) - 1.5, y - h / 2, 3, h), QColor(es.LINEA))
        if self.cambio and self.cambio[0] == k and r.left() < x(self.cambio[1]) < r.right():
            self._bandera(d, x(self.cambio[1]), onda)
        # La canción completa
        riel = QRectF(r.left() + 14, r.bottom() - mini - 2, r.width() - 22, mini)
        total = p.get("duracion") or (dib.n * dib.paso if dib else 0) or 1.0
        en = lambda s: riel.left() + riel.width() * min(1.0, max(0.0, s / total))
        if dib and dib.n:
            d.setOpacity(0.75)
            d.drawPixmap(riel, dib.entera(max(10, round(riel.width())), 24), QRectF(0, 0, max(10, round(riel.width())), 24))
            d.setOpacity(1)
        d.fillRect(QRectF(riel.left(), riel.top(), en(pos) - riel.left(), mini), QColor(19, 18, 16, 150))
        if self.cambio and self.cambio[0] == k:
            d.fillRect(QRectF(en(self.cambio[1]) - 2, riel.top() - 1, 4, mini + 2), QColor(es.VERDE))
        d.fillRect(QRectF(en(pos) - 1.5, riel.top() - 1, 3, mini + 2), QColor(es.PAPEL))
        d.fillRect(QRectF(r.left(), r.top(), 7, r.height()), tinta)
        self._nombre(d, r, p, tinta, not dib or not dib.n, dib is not None, aguja)
        d.restore()

    def _bandera(self, d: QPainter, x: float, r: QRectF) -> None:
        d.fillRect(QRectF(x - 1.5, r.top(), 3, r.height()), QColor(es.VERDE))
        f = es.texto(round((15 if self.amplia else 12) * self.escala), True)
        w, h = QFontMetricsF(f).horizontalAdvance("Cambio") + 12, f.pixelSize() * 1.45
        d.fillRect(QRectF(x, r.top(), w, h), QColor(es.VERDE))
        d.setFont(f)
        d.setPen(QColor(es.NEGRO))
        d.drawText(QRectF(x, r.top(), w, h), Qt.AlignmentFlag.AlignCenter, "Cambio")

    def _nombre(self, d: QPainter, r: QRectF, p: dict, tinta: QColor, sin: bool, llego: bool, aguja: float) -> None:
        f = es.texto(round((18 if self.amplia else 13) * self.escala), True)
        m, papel = QFontMetricsF(f), {"suena": "Suena", "sale": "Se va", "entra": "Entra", "sigue": "Sigue"}.get(p["papel"], "")
        dice = f"{papel}: {corto(p.get('nombre', ''))}"
        s = m.elidedText(dice, Qt.TextElideMode.ElideRight, aguja - 60)
        caja = QRectF(r.left() + 14, r.top() + 4, m.horizontalAdvance(s) + 16, f.pixelSize() * 1.45)
        d.setPen(Qt.PenStyle.NoPen)
        d.setBrush(tinta)
        d.drawRoundedRect(caja, 4, 4)
        d.setFont(f)
        d.setPen(QColor(es.NEGRO))
        d.drawText(caja, Qt.AlignmentFlag.AlignCenter, s)
        if sin:
            d.setPen(QColor(es.TENUE))
            d.drawText(QRectF(aguja + 20, r.top() + 4, r.width() - aguja - 30, caja.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "Sin ondas para esta canción" if llego else "Leyendo sus ondas...")

    def _leyenda(self, d: QPainter, r: QRectF) -> None:
        f = es.texto(round(14 * self.escala))
        m, x = QFontMetricsF(f), r.left() + 14
        d.setFont(f)
        for _, nombre, tinta in CAPAS:
            d.setPen(Qt.PenStyle.NoPen)
            d.setBrush(QColor(tinta))
            d.drawRoundedRect(QRectF(x, r.center().y() - 5, 12, 12), 3, 3)
            d.setPen(QColor(es.TENUE))
            w = m.horizontalAdvance(nombre) + 4
            d.drawText(QRectF(x + 18, r.top() + 2, w, r.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, nombre)
            x += w + 38
