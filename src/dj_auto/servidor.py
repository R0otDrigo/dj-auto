"""Servidor local mínimo para las páginas del proyecto. Solo atiende a esta PC."""

from __future__ import annotations

import json
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import unquote


def crear(puerto: int, pagina: Path, leer: Callable[[str], object], audio: Callable[[str], Path | None],
          cambiar: Callable[[str, dict], object]) -> ThreadingHTTPServer:
    """`leer` atiende /api/..., `audio` traduce /audio/... a un archivo y `cambiar` atiende los POST."""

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

        def _responder(self, hacer) -> None:
            try:
                self._json(200, hacer())
            except LookupError:
                self._json(404, {"error": "no existe"})
            except (ValueError, TypeError) as e:
                self._json(400, {"error": str(e)})
            except Exception as e:  # la página debe mostrar el fallo, no quedarse muda
                self._json(500, {"error": f"No se pudo completar: {e}"})

        def do_GET(self):
            ruta = self.path.split("?")[0]
            if not self._local():
                self._json(403, {"error": "solo local"})
            elif ruta == "/":
                self._enviar(200, pagina.read_bytes(), "text/html; charset=utf-8")
            elif ruta.startswith("/audio/"):
                archivo = audio(unquote(ruta.removeprefix("/audio/")))  # tildes y ñ
                if archivo and archivo.is_file():
                    self._audio(archivo)
                else:
                    self._json(404, {"error": "falta el audio"})
            else:
                self._responder(lambda: leer(ruta))

        def _audio(self, archivo: Path) -> None:
            """Entrega el WAV por partes para poder saltar a cualquier segundo."""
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
            largo = self.headers.get("Content-Length", "0")
            if not largo.isdigit():
                self.close_connection = True
                return self._json(400, {"error": "largo inválido"})
            cuerpo = self.rfile.read(min(int(largo), 1_000_000))
            if not self._local() or self.headers.get("Content-Type") != "application/json":
                return self._json(403, {"error": "solo local"})
            self._responder(lambda: cambiar(self.path, json.loads(cuerpo)))

    return ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)


def servir(servidor: ThreadingHTTPServer, abrir: bool) -> None:
    direccion = f"http://127.0.0.1:{servidor.server_port}"
    print(f"Página lista en {direccion}. Cierra con Ctrl+C.", flush=True)
    if abrir:
        webbrowser.open(direccion)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
