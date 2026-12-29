"""Colores y letras. La idea es un cartel de cumbia: tintas vivas sobre papel negro, y letra gruesa y angosta que se lee de lejos."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QPainter, QPixmap, QPolygonF

FONDO, PANEL, ALTO, LINEA = "#131210", "#1D1B18", "#2C2925", "#4A443D"
PAPEL, TENUE, NEGRO = "#F7F1E3", "#C2B9A8", "#14110B"
AMARILLO, ROSA, VERDE, NARANJA, CELESTE, CORAL, LIMON, CREMA = "#FFE12B", "#FF6FA9", "#41E07F", "#FF9A3C", "#45D3EE", "#FF7565", "#C4F23A", "#F2E6CF"
TINTAS = (AMARILLO, ROSA, VERDE, NARANJA, CELESTE, CORAL, LIMON, CREMA)


# La primera que haya: Windows trae las suyas y cada Linux las que quiso
DE_CARTEL = "Bahnschrift", "Roboto Condensed", "Barlow Condensed", "Arial Narrow", "Liberation Sans Narrow", "Nimbus Sans Narrow", "Arial"
DE_TEXTO = "Segoe UI", "Open Sans", "Noto Sans", "Roboto", "Inter", "Cantarell", "Liberation Sans", "Nimbus Sans", "DejaVu Sans"


def _primera(nombres) -> str:
    """En Linux una letra repetida viene con su fabricante al lado, "Nimbus Sans [urw]", y alguna de las copias solo trae la cursiva."""
    derecha = lambda f: any(not QFontDatabase.italic(f, e) and QFontDatabase.bold(f, e) for e in QFontDatabase.styles(f))
    hay = {f.split(" [")[0]: f for f in sorted(QFontDatabase.families(), key=derecha)}
    return next((hay[n] for n in nombres if n in hay), "")


def repartir_tintas(generos) -> dict[str, str]:
    """Un color fijo por género mientras no cambie la biblioteca."""
    return {g: TINTAS[i % len(TINTAS)] for i, g in enumerate(sorted(generos))}


def mezclar_tintas(a: str, b: str, parte: float) -> QColor:
    """De `a` (parte 0) a `b` (parte 1)."""
    x, y = QColor(a), QColor(b)
    return QColor(*(round(p + (q - p) * parte) for p, q in zip(x.getRgb()[:3], y.getRgb()[:3])))


@lru_cache
def letra_cartel() -> str:
    return _primera(DE_CARTEL) or familia()


@lru_cache
def familia() -> str:
    """La letra de todo lo demás."""
    return _primera(DE_TEXTO)


@lru_cache(maxsize=512)
def cartel(px: int, grueso: bool = True) -> QFont:
    """Letra de cartel: angosta y gruesa."""
    f = QFont(letra_cartel())
    f.setPixelSize(max(8, int(px)))
    if letra_cartel() == "Bahnschrift":
        f.setVariableAxis(QFont.Tag("wdth"), 78)
        f.setVariableAxis(QFont.Tag("wght"), 700 if grueso else 500)
    f.setWeight(QFont.Weight.Bold if grueso else QFont.Weight.Medium)
    return f


@lru_cache(maxsize=512)
def texto(px: int, grueso: bool = False) -> QFont:
    f = QFont(familia())
    f.setPixelSize(max(8, int(px)))
    f.setWeight(QFont.Weight.DemiBold if grueso else QFont.Weight.Normal)
    return f


def _partir(palabras: list[str], m: QFontMetricsF, ancho: float) -> list[str] | None:
    """Reparte en líneas. None si una palabra sola no cabe."""
    lineas = [""]
    for p in palabras:
        junto = f"{lineas[-1]} {p}".strip()
        if m.horizontalAdvance(junto) <= ancho:
            lineas[-1] = junto
        elif m.horizontalAdvance(p) > ancho:
            return None
        else:
            lineas.append(p)
    return lineas


@lru_cache(maxsize=1024)
def encajar(s: str, ancho: int, alto: int, maximo: int, minimo: int, lineas: int = 2) -> tuple[QFont, tuple[str, ...]]:
    """La letra de cartel más grande con la que el texto entra. Si ni la mínima alcanza, se corta con puntos."""
    for px in range(int(maximo), int(minimo) - 1, -2):
        f = cartel(px)
        m = QFontMetricsF(f)
        r = _partir(s.split(), m, ancho)
        if r and len(r) <= lineas and len(r) * px * 1.02 <= alto:
            return f, tuple(r)
    f = cartel(int(minimo))
    m, resto, r = QFontMetricsF(f), s.split(), []
    cuantas = max(1, min(lineas, int(alto / (minimo * 1.02))))
    while resto and len(r) < cuantas - 1:
        k = next((k for k in range(len(resto), 0, -1) if m.horizontalAdvance(" ".join(resto[:k])) <= ancho), 0)
        if not k:
            break
        r.append(" ".join(resto[:k]))
        resto = resto[k:]
    if resto:
        r.append(m.elidedText(" ".join(resto), Qt.TextElideMode.ElideRight, ancho))
    return f, tuple(r)


def icono() -> QIcon:
    """Dos tintas y un corte en diagonal: una canción que pasa a otra."""
    i = QIcon()
    for n in (16, 24, 32, 48, 64, 256):
        p = QPixmap(n, n)
        p.fill(QColor(AMARILLO))
        d = QPainter(p)
        d.setRenderHint(QPainter.RenderHint.Antialiasing)
        d.setPen(Qt.PenStyle.NoPen)
        d.setBrush(QColor(NEGRO))
        d.drawPolygon(QPolygonF([QPointF(n * a, n * b) for a, b in ((0.62, 0), (0.80, 0), (0.38, 1), (0.20, 1))]))
        d.setBrush(QColor(ROSA))
        d.drawPolygon(QPolygonF([QPointF(n * a, n * b) for a, b in ((0.80, 0), (1, 0), (1, 1), (0.38, 1))]))
        d.end()
        i.addPixmap(p)
    return i


def hoja(e: float) -> str:
    """Hoja de estilos. `e` agranda toda la letra."""
    t = lambda px: f"{round(px * e)}px"
    return f"""
* {{ font-family: "{familia()}"; font-size: {t(15)}; color: {PAPEL}; }}
QMainWindow, QDialog, QWidget#fondo {{ background: {FONDO}; }}
QToolTip {{ background: {PAPEL}; color: {NEGRO}; border: 0; padding: 6px; }}
QLabel {{ background: transparent; }}
QLabel[tenue="true"] {{ color: {TENUE}; }}
QLabel[seccion="true"] {{ font-size: {t(17)}; font-weight: 600; }}
QLabel#marca {{ font-family: "{letra_cartel()}"; font-size: {t(25)}; font-weight: 700; }}

QPushButton {{ background: {ALTO}; border: 2px solid {ALTO}; border-radius: 6px; padding: {t(7)} {t(15)}; font-weight: 600; }}
QPushButton:hover {{ background: #3A362F; border-color: #3A362F; }}
QPushButton:pressed {{ background: {LINEA}; }}
QPushButton:focus {{ border-color: {PAPEL}; }}
QPushButton:disabled {{ color: #968D7F; background: transparent; border-color: {ALTO}; }}
QPushButton::menu-indicator {{ width: 0; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINEA}; padding: 6px; }}
QMenu::item {{ padding: {t(8)} {t(22)}; border-radius: 4px; }}
QMenu::item:selected {{ background: {ALTO}; }}
QMenu::separator {{ height: 1px; background: {LINEA}; margin: 6px 4px; }}
QPushButton[arriba="true"] {{ padding: {t(7)} {t(7)}; }}
QPushButton[principal="true"] {{ background: {PAPEL}; border-color: {PAPEL}; color: {NEGRO}; font-size: {t(17)}; }}
QPushButton[principal="true"]:hover {{ background: #FFFFFF; border-color: #FFFFFF; }}
QPushButton[principal="true"]:focus {{ border-color: {CELESTE}; }}
QPushButton[principal="true"]:disabled {{ background: {ALTO}; border-color: {ALTO}; color: #9A9184; }}
QPushButton[buena="true"] {{ background: {VERDE}; border-color: {VERDE}; color: {NEGRO}; font-size: {t(18)}; padding: {t(7)} {t(19)}; }}
QPushButton[mala="true"] {{ background: {CORAL}; border-color: {CORAL}; color: {NEGRO}; font-size: {t(18)}; padding: {t(7)} {t(19)}; }}
QPushButton[buena="true"]:disabled {{ background: transparent; border-color: #2F5A40; color: #74A889; }}
QPushButton[mala="true"]:disabled {{ background: transparent; border-color: #6B3A34; color: #C08A82; }}
QPushButton[buena="true"]:hover {{ background: #6BEB9D; }}
QPushButton[mala="true"]:hover {{ background: #FF9689; }}
QPushButton[buena="true"]:focus, QPushButton[mala="true"]:focus {{ border-color: {PAPEL}; }}
QPushButton[plano="true"] {{ background: transparent; border-color: transparent; color: {TENUE}; padding: {t(4)} {t(8)}; }}
QPushButton[plano="true"]:hover {{ color: {PAPEL}; background: {ALTO}; }}
QPushButton[plano="true"]:focus {{ border-color: {PAPEL}; color: {PAPEL}; }}
QPushButton[tramo="true"] {{ border-radius: 0; background: {PANEL}; border: 2px solid {LINEA}; margin: 0; padding: {t(6)} {t(11)}; font-weight: 400; }}
QPushButton[tramo="true"]:checked {{ background: {PAPEL}; border-color: {PAPEL}; color: {NEGRO}; font-weight: 600; }}
QPushButton[tramo="true"]:focus {{ border-color: {CELESTE}; }}

QLineEdit, QComboBox {{ background: {PANEL}; border: 2px solid {LINEA}; border-radius: 6px; padding: {t(6)} {t(10)}; selection-background-color: {CELESTE}; selection-color: {NEGRO}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {PAPEL}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINEA}; selection-background-color: {ALTO}; selection-color: {PAPEL}; outline: 0; }}

QListView, QListWidget {{ background: {PANEL}; border: 2px solid {PANEL}; border-radius: 6px; outline: 0; }}
QListView:focus, QListWidget:focus {{ border-color: {TENUE}; }}
QListWidget::item:selected {{ background: {LINEA}; }}
QListWidget::item:hover:!selected {{ background: {ALTO}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINEA}; border-radius: 4px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: #6B6358; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}

QSlider {{ min-height: 26px; }}
QSlider::groove:horizontal {{ background: {LINEA}; height: 8px; border-radius: 4px; }}
QSlider::sub-page:horizontal {{ background: {PAPEL}; border-radius: 4px; }}
QSlider::handle:horizontal {{ background: {PAPEL}; width: 20px; height: 20px; margin: -7px 0; border-radius: 10px; border: 2px solid {FONDO}; }}
QSlider::handle:horizontal:focus {{ background: {CELESTE}; }}
QProgressBar {{ background: {ALTO}; border: 0; border-radius: 4px; min-height: 12px; max-height: 12px; }}
QProgressBar::chunk {{ background: {VERDE}; border-radius: 4px; }}
"""


def marcar(w, **p):
    """Propiedades que la hoja de estilos reconoce: principal, tenue, plano..."""
    for k, v in p.items():
        w.setProperty(k, "true" if v else "false")
    w.style().unpolish(w)
    w.style().polish(w)
    return w
