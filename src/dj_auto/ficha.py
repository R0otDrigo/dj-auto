"""Fichas de canciones en SQLite. El análisis automático y las correcciones van separados."""

from __future__ import annotations

import json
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


def genero(ficha: dict) -> str:
    """Primera carpeta dentro de musica/, o vacío si la canción está suelta."""
    partes = Path(ficha["ruta"]).parts
    return unicodedata.normalize("NFC", partes[0]) if len(partes) > 1 else ""


class Biblioteca:
    def __init__(self, carpeta: Path):
        carpeta.mkdir(parents=True, exist_ok=True)
        self.archivo = carpeta / "biblioteca.sqlite"
        with closing(self._abrir()) as c, c:
            c.executescript(ESQUEMA)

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

    def actualizar_ruta(self, id: str, ruta: str) -> None:
        with closing(self._abrir()) as c, c:
            c.execute("UPDATE canciones SET ruta=? WHERE id=?", (ruta, id))
