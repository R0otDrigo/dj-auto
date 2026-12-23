"""Página local para escuchar los clics, votar y corregir. Solo atiende a esta PC."""

from __future__ import annotations

import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from dj_auto import servidor
from dj_auto.analisis import correccion
from dj_auto.config import carpeta, prueba_fase0
from dj_auto.ficha import Biblioteca, genero
from dj_auto.proceso import generar_clics, ruta_clics

PAGINA = Path(__file__).with_name("revision.html")


def crear_servidor(cfg: dict, puerto: int) -> ThreadingHTTPServer:
    biblioteca = Biblioteca(carpeta(cfg, "biblioteca"))
    candado = threading.Lock()
    de_prueba, _ = prueba_fase0(cfg)

    def resumen(f: dict) -> dict:
        t, u = correccion.aplicar(f["tiempos"], f["unos"], f["correcciones"],
                                  cfg["beats"]["tiempos_por_compas"], f["duracion"])
        return {
            "id": f["id"], "genero": genero(f), "prueba": f["id"] in de_prueba,
            "nombre": Path(f["ruta"]).stem, "bpm": round(f["bpm"], 1),
            "confianza": round(min(f["confianza_beat"], f["confianza_uno"]), 2),
            "dudosa": min(f["confianza_beat"], f["confianza_uno"]) < cfg["beats"]["confianza_minima"],
            "veredicto": f["veredicto"], "correcciones": len(f["correcciones"]),
            "tiempos": [round(float(x), 4) for x in t], "unos": [int(x) for x in u],
        }

    def cambiar(datos: dict) -> dict:
        with candado:
            f = biblioteca.leer(str(datos.get("id")))
            if not f:
                raise ValueError("Canción desconocida")
            accion = datos.get("accion")
            if accion == "votar":
                if datos.get("veredicto") not in ("bien", "mal"):
                    raise ValueError("Voto desconocido")
                if f["correcciones"] and datos["veredicto"] == "bien":
                    raise ValueError("El voto es sobre el análisis automático y esta canción ya fue corregida")
                biblioteca.votar(f["id"], datos["veredicto"])
            elif accion in ("corregir", "deshacer"):
                ops = f["correcciones"]
                ops = ops + [datos["operacion"]] if accion == "corregir" else ops[:-1]
                f["correcciones"] = ops
                correccion.aplicar(f["tiempos"], f["unos"], ops,
                                   cfg["beats"]["tiempos_por_compas"], f["duracion"])
                generar_clics(cfg, f)
                # Si hizo falta corregir, el análisis automático falló
                biblioteca.corregir(f["id"], ops, "mal" if ops else None)
            else:
                raise ValueError("Acción desconocida")
            return resumen(biblioteca.leer(f["id"]))

    def leer(ruta: str):
        if ruta != "/api/canciones":
            raise LookupError(ruta)
        return [resumen(f) for f in biblioteca.todas()]

    def audio(id: str) -> Path | None:
        f = biblioteca.leer(id)
        return ruta_clics(cfg, f) if f else None

    return servidor.crear(puerto, PAGINA, leer, audio, lambda _, datos: cambiar(datos))


def servir(cfg: dict, puerto: int, abrir: bool = True) -> None:
    servidor.servir(crear_servidor(cfg, puerto), abrir)
