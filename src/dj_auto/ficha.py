"""Fichas de canciones en SQLite. El análisis automático y las correcciones van separados."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path

import numpy as np

ESQUEMA = """
CREATE TABLE IF NOT EXISTS canciones (
    id TEXT PRIMARY KEY,
    ruta TEXT NOT NULL,
    duracion REAL NOT NULL,
    modelo TEXT NOT NULL,
    bpm REAL NOT NULL,
    confianza_beat REAL NOT NULL,
    confianza_uno REAL NOT NULL,
    tiempos TEXT NOT NULL,
    unos TEXT NOT NULL,
    mapa_tempo TEXT NOT NULL,
    segundos_analisis REAL NOT NULL,
    correcciones TEXT NOT NULL DEFAULT '[]',
    veredicto TEXT CHECK (veredicto IN ('bien', 'mal'))
);
"""


MARCA = "no-sirve.txt"   # queda junto a las capas de una canción que no se pudo medir


def sirve(base: Path) -> bool:
    """¿Está lista para la fiesta? Con capas pero sin poder medirse, no."""
    from dj_auto.analisis.capas import existen

    return existen(base / "capas") and not (base / MARCA).exists()


def muy_corta(cfg: dict, ficha: dict) -> bool:
    return ficha["duracion"] < cfg["dj"]["resto_b_s"]


def utiles(cfg: dict, fichas: list[dict]) -> list[dict]:
    """Sin las que no podrían mezclarse nunca: sin pulso, o tan cortas que no caben una entrada y una salida."""
    return [f for f in fichas if f["bpm"] > 0 and not muy_corta(cfg, f)]


def genero(ficha: dict) -> str:
    """El que se guardó al agregarla. Si no hay, la primera carpeta dentro de musica/, o vacío si está suelta."""
    if ficha.get("genero"):
        return ficha["genero"]
    ruta = Path(ficha["ruta"])
    partes = (ruta.parent.name, "") if ruta.is_absolute() else ruta.parts
    return unicodedata.normalize("NFC", partes[0]) if len(partes) > 1 else ""


def plano(s: str) -> str:
    """Minúsculas y sin tildes, para buscar."""
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn").strip()


def artista_titulo(nombre: str) -> tuple[str, str]:
    """De "01 - Avicii - Wake Me Up (Official Video)" a ("Avicii", "Wake Me Up")."""
    s = re.sub(r"\s*[(\[][^)\]]*\b(official|oficial|video|audio|lyrics?|letra|hd|hq|4k)\b[^)\]]*[)\]]", "", nombre, flags=re.I)
    s = re.sub(r"^\d{1,3}\s*[-._)]\s*(?=\S)", "", s.strip())
    artista, separa, titulo = s.partition(" - ")
    return (artista.strip(), titulo.strip()) if separa and titulo.strip() else ("", s.strip() or nombre)


class Biblioteca:
    def __init__(self, carpeta: Path):
        carpeta.mkdir(parents=True, exist_ok=True)
        self.archivo = carpeta / "biblioteca.sqlite"
        with closing(self._abrir()) as c, c:
            c.executescript(ESQUEMA)
            if "genero" not in {f["name"] for f in c.execute("PRAGMA table_info(canciones)")}:
                try:
                    c.execute("ALTER TABLE canciones ADD COLUMN genero TEXT")
                except sqlite3.OperationalError:   # otro proceso la agregó en este instante
                    pass

    def _abrir(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.archivo)
        c.row_factory = sqlite3.Row
        return c

    def guardar(self, id: str, ruta: str, duracion: float, modelo: str, beats, segundos: float) -> None:
        """Conserva las correcciones. El veredicto solo se conserva si los beats no cambiaron."""
        previa = self.leer(id)
        iguales = bool(
            previa and len(previa["tiempos"]) == len(beats.tiempos)
            and np.allclose(previa["tiempos"], beats.tiempos, atol=0.002)
            and np.array_equal(np.array(previa["unos"], bool), beats.unos)
        )
        with closing(self._abrir()) as c, c:
            c.execute(
                """INSERT INTO canciones (id, ruta, duracion, modelo, bpm, confianza_beat, confianza_uno,
                       tiempos, unos, mapa_tempo, segundos_analisis)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET ruta=excluded.ruta, duracion=excluded.duracion,
                       modelo=excluded.modelo, bpm=excluded.bpm, confianza_beat=excluded.confianza_beat,
                       confianza_uno=excluded.confianza_uno, tiempos=excluded.tiempos, unos=excluded.unos,
                       mapa_tempo=excluded.mapa_tempo, segundos_analisis=excluded.segundos_analisis,
                       veredicto=CASE WHEN ? THEN veredicto ELSE NULL END""",
                (
                    id, ruta, duracion, modelo, beats.bpm, beats.confianza_beat, beats.confianza_uno,
                    json.dumps(np.round(beats.tiempos, 5).tolist()),
                    json.dumps(np.asarray(beats.unos, dtype=int).tolist()),
                    json.dumps(np.round(beats.mapa_tempo(), 2).tolist()),
                    segundos, iguales,
                ),
            )

    def leer(self, id: str) -> dict | None:
        with closing(self._abrir()) as c:
            fila = c.execute("SELECT * FROM canciones WHERE id=?", (id,)).fetchone()
        return self._convertir(fila) if fila else None

    def todas(self) -> list[dict]:
        with closing(self._abrir()) as c:
            filas = c.execute("SELECT * FROM canciones ORDER BY ruta COLLATE NOCASE").fetchall()
        return [self._convertir(f) for f in filas]

    def lista(self) -> list[dict]:
        """Solo lo que se muestra: con cientos de canciones, leer los beats de todas es lento."""
        with closing(self._abrir()) as c:
            return [dict(f) for f in c.execute("SELECT id, ruta, duracion, bpm, genero FROM canciones ORDER BY ruta COLLATE NOCASE")]

    @staticmethod
    def _convertir(fila: sqlite3.Row) -> dict:
        d = dict(fila)
        for campo in ("tiempos", "unos", "mapa_tempo", "correcciones"):
            d[campo] = json.loads(d[campo])
        return d

    def corregir(self, id: str, operaciones: list[dict], veredicto: str | None) -> None:
        with closing(self._abrir()) as c, c:
            c.execute(
                "UPDATE canciones SET correcciones=?, veredicto=? WHERE id=?",
                (json.dumps(operaciones), veredicto, id),
            )

    def votar(self, id: str, veredicto: str | None) -> None:
        with closing(self._abrir()) as c, c:
            c.execute("UPDATE canciones SET veredicto=? WHERE id=?", (veredicto, id))

    def poner(self, ficha: dict) -> None:
        """Guarda una ficha completa tal como llega de otra PC, con sus correcciones."""
        with closing(self._abrir()) as c, c:
            columnas = [x[1] for x in c.execute("PRAGMA table_info(canciones)") if x[1] in ficha]
            valores = [json.dumps(ficha[k]) if isinstance(ficha[k], list) else ficha[k] for k in columnas]
            c.execute(f"INSERT OR REPLACE INTO canciones ({','.join(columnas)}) VALUES ({','.join('?' * len(columnas))})", valores)

    def actualizar_ruta(self, id: str, ruta: str, genero=...) -> None:
        """Sin `genero` no se toca; None vuelve a tomar el de la carpeta."""
        with closing(self._abrir()) as c, c:
            c.execute("UPDATE canciones SET ruta=? WHERE id=?", (ruta, id))
            if genero is not ...:
                c.execute("UPDATE canciones SET genero=? WHERE id=?", (genero, id))
