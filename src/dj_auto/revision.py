"""Página local para escuchar los clics, votar y corregir. Solo atiende a esta PC."""

from __future__ import annotations

import json
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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

    class Manejador(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def _local(self) -> bool:
            # Evita que otra página web use este servidor
            return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

        def _enviar(self, codigo: int, cuerpo: bytes, tipo: str) -> None:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, codigo: int, datos) -> None:
            self._enviar(codigo, json.dumps(datos).encode(), "application/json")

        def do_GET(self):
            ruta = self.path.split("?")[0]
            if not self._local():
                self._json(403, {"error": "solo local"})
            elif ruta == "/":
                self._enviar(200, PAGINA.read_bytes(), "text/html; charset=utf-8")
            elif ruta == "/api/canciones":
                self._json(200, [resumen(f) for f in biblioteca.todas()])
            elif ruta.startswith("/audio/"):
                f = biblioteca.leer(ruta.removeprefix("/audio/"))
                self._audio(ruta_clics(cfg, f)) if f else self._json(404, {"error": "no existe"})
            else:
                self._json(404, {"error": "no existe"})

        def _audio(self, archivo: Path) -> None:
            """Entrega el WAV por partes para poder saltar a cualquier segundo."""
            if not archivo.exists():
                return self._json(404, {"error": "falta el WAV; vuelve a analizar"})
            total = archivo.stat().st_size
            pedido = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            inicio = int(pedido[1]) if pedido else 0
            fin = min(int(pedido[2]) if pedido and pedido[2] else total - 1, total - 1)
            if inicio > fin:
                return self._json(416, {"error": "rango inválido"})
            self.send_response(206 if pedido else 200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(fin - inicio + 1))
            if pedido:
                self.send_header("Content-Range", f"bytes {inicio}-{fin}/{total}")
            self.end_headers()
            try:
                with open(archivo, "rb") as f:
                    f.seek(inicio)
                    falta = fin - inicio + 1
                    while falta > 0 and (parte := f.read(min(262144, falta))):
                        self.wfile.write(parte)
                        falta -= len(parte)
            except ConnectionError:
                self.close_connection = True  # el navegador saltó a otro punto

        def do_POST(self):
            largo = int(self.headers.get("Content-Length", 0))
            cuerpo = self.rfile.read(min(largo, 1_000_000))
            if not self._local() or self.headers.get("Content-Type") != "application/json":
                return self._json(403, {"error": "solo local"})
            try:
                self._json(200, cambiar(json.loads(cuerpo)))
            except (ValueError, KeyError, TypeError) as e:
                self._json(400, {"error": str(e)})
            except Exception as e:  # la página debe mostrar el fallo, no quedarse muda
                self._json(500, {"error": f"No se pudo guardar: {e}"})

    return ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)


def servir(cfg: dict, puerto: int, abrir: bool = True) -> None:
    servidor = crear_servidor(cfg, puerto)
    direccion = f"http://127.0.0.1:{puerto}"
    print(f"Página lista en {direccion}. Cierra con Ctrl+C.", flush=True)
    if abrir:
        webbrowser.open(direccion)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
