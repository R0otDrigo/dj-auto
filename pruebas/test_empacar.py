"""Lo rápido del paquete: que nada personal pase la comprobación, descargas verificadas y arranque del programa instalado."""

import hashlib
import json
import os
import re
import sys
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from dj_auto import instalado, modelos
from dj_auto.config import RAIZ

sys.path.insert(0, str(RAIZ / "herramientas"))
import empacar  # noqa: E402

INSTALADOR = RAIZ / "herramientas" / "instalador"


def test_comprobar_detecta_lo_personal(tmp_path):
    paquete, privada = tmp_path / "paquete", tmp_path / "musica"
    (paquete / "src").mkdir(parents=True)
    privada.mkdir()
    (privada / "tema.mp3").write_bytes(b"cancion de prueba")
    (paquete / "src" / "bien.py").write_text("x = 1  # C:\\Users\\Public\n", "utf-8")
    (paquete / "fase0_votos.json").write_text('{"minimo": 0, "canciones": []}', "utf-8")
    marcas = [m for t in (r"c:\users\persona", "persona@correo.com") for m in (t.encode(), t.encode("utf-16-le"))]
    revisar = lambda: empacar.comprobar(paquete, marcas, [privada])
    assert revisar() == []
    malos = {
        "tema.mp3": b"otra cosa", "votos.jsonl": b"{}", "biblioteca.sqlite": b"x", "copia.bin": b"cancion de prueba",
        "ruta.pyc": rb"..C:\Users\Persona\cosas..", "ancho.dll": "Persona@Correo.com".encode("utf-16-le"),
    }
    for nombre, datos in malos.items():
        (paquete / nombre).write_bytes(datos)
        assert len(revisar()) == 1 and revisar()[0].startswith(nombre)
        (paquete / nombre).unlink()
    (paquete / "fase0_votos.json").write_text('{"minimo": 27, "canciones": [{"id": "a", "veredicto": "bien"}]}', "utf-8")
    assert revisar() == ["fase0_votos.json: trae votos"]


def test_lo_ya_entrenado_viaja_sin_nada_personal(tmp_path):
    destino = tmp_path / empacar.BASE_VOTOS
    destino.parent.mkdir(parents=True)
    texto = (RAIZ / empacar.BASE_VOTOS).read_text("utf-8")
    destino.write_text(texto, "utf-8")
    assert empacar.comprobar(tmp_path, [], []) == []
    fila = json.loads(texto.splitlines()[0])
    for mala in (fila | {"comentario": "x"}, fila | {"cuando": "2026"}, fila | {"mezcla": fila["mezcla"] | {"a": "Canción"}}, fila | {"sesion": "entrenar-1"}):
        destino.write_text(texto + json.dumps(mala) + "\n", "utf-8")
        assert len(empacar.comprobar(tmp_path, [], [])) == 1
    destino.rename(tmp_path / "base_votos.jsonl")      # en otro sitio no se permite
    assert len(empacar.comprobar(tmp_path, [], [])) == 1


def test_marca_partida_entre_dos_lecturas(tmp_path):
    (tmp_path / "grande.bin").write_bytes(b"0" * (2**24 - 5) + b"c:/users/persona" + b"0" * 100)
    assert len(empacar.comprobar(tmp_path, [b"c:/users/persona"], [])) == 1


def test_marcas_de_esta_pc():
    marcas = empacar._marcas()
    casa = str(Path.home()).lower()
    assert casa.encode() in marcas and casa.replace("\\", "/").encode() in marcas and casa.encode("utf-16-le") in marcas
    assert all(len(m) > 6 for m in marcas)   # una marca corta daría falsas alarmas


def test_versiones_iguales_a_las_de_desarrollo():
    """El paquete CPU usa las mismas versiones que uv.lock, y cada una lleva su hash."""
    fijas = {p["name"]: p["version"].split("+")[0] for p in tomllib.loads((RAIZ / "uv.lock").read_text("utf-8"))["package"]}
    for nombre in ("requisitos-cpu.txt", "requisitos-cuda.txt"):
        texto = (INSTALADOR / nombre).read_text("utf-8")
        paquetes = re.findall(r"^([\w.-]+)==([^\s+]+)(?:\+\w+)? (.*)", texto, re.M)
        assert paquetes and {n: v for n, v, _ in paquetes} == {n: fijas[n] for n, _, _ in paquetes}
        assert len(paquetes) == len(re.findall(r"^[\w.-]+==[^\\\n]*(?:\\\n +)?--hash=sha256:", texto, re.M))
        assert "+cu" not in texto or nombre == "requisitos-cuda.txt"


def test_desinstalador_no_toca_musica_ni_lo_ajeno():
    texto = (INSTALADOR / "dj-auto.iss").read_text("utf-8")
    propias = re.search(r"Propias := \[(.*?)\]", texto)[1]
    assert "musica" not in propias and "PrivilegesRequired=lowest" in texto and "MB_DEFBUTTON2" in texto and "BORRARDATOS|no" in texto
    assert "[UninstallDelete]" not in texto and not re.search(r"DelTree\((?!CarpetaDatos \+ '\\' \+ Propias)", texto)


def test_modelos_fijados():
    for nombre, archivos in modelos.LISTA.items():
        for x in archivos.values():
            assert x["url"].startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", x["sha256"]) and x["bytes"] > 0
            assert nombre == "beats" or re.search(r"/resolve/[0-9a-f]{40}/", x["url"])   # revisión fija, no "main"
    assert list(modelos.LISTA["songformer"])[-1] == "model.safetensors"   # el análisis lo toma como señal de que está todo


@pytest.fixture
def servidor():
    """Sirve `datos` y permite cortar la primera respuesta a la mitad."""
    class Manejador(BaseHTTPRequestHandler):
        datos, cortar, pedidos = os.urandom(300_000), False, []

        def log_message(self, *_):
            pass

        def do_GET(self):
            clase = type(self)
            rango = self.headers.get("Range")
            clase.pedidos.append(rango)
            desde = int(rango[6:-1]) if rango else 0
            cuerpo = self.datos[desde:]
            self.send_response(206 if rango else 200)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo[: len(cuerpo) // 2] if clase.cortar else cuerpo)
            clase.cortar = False

    s = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield Manejador, f"http://127.0.0.1:{s.server_port}/modelo.bin"
    s.shutdown()


def test_descarga_continua_y_verifica(servidor, tmp_path):
    m, url = servidor
    suma, destino = hashlib.sha256(m.datos).hexdigest(), tmp_path / "a" / "modelo.bin"
    m.cortar = True
    modelos.bajar(url, destino, len(m.datos), suma)
    assert destino.read_bytes() == m.datos and m.pedidos == [None, "bytes=150000-"]
    with pytest.raises(modelos.ErrorDescarga, match="no es el archivo esperado"):
        modelos.bajar(url, tmp_path / "otro.bin", len(m.datos), "0" * 64)
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["modelo.bin"]


def test_sin_internet_lo_dice(tmp_path):
    with pytest.raises(modelos.ErrorDescarga, match="Revisa el internet"):
        modelos.bajar("http://127.0.0.1:9/x", tmp_path / "x", 10, "0" * 64)


def test_demucs_ya_bajado_no_usa_internet(tmp_path, monkeypatch):
    monkeypatch.setitem(modelos.LISTA, "demucs", {n: x | {"bytes": 3} for n, x in modelos.LISTA["demucs"].items()})
    revision = modelos.LISTA["demucs"]["htdemucs.yaml"]["url"].split("/")[-2]
    sitio = tmp_path / "hf" / modelos.DEMUCS / "snapshots" / revision
    sitio.mkdir(parents=True)
    for n in modelos.LISTA["demucs"]:
        (sitio / n).write_bytes(b"abc")
    monkeypatch.setattr(modelos, "bajar", lambda *_: pytest.fail("no debía descargar"))
    modelos.asegurar_demucs(tmp_path, avisar=lambda *_: None)
    assert (tmp_path / "hf" / modelos.DEMUCS / "refs" / "main").read_text() == revision


def test_carpeta_de_datos_del_instalado(tmp_path, monkeypatch):
    monkeypatch.setattr(instalado, "RAIZ", tmp_path)
    monkeypatch.delenv("DJ_AUTO_DATOS", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert instalado.carpeta_elegida() == tmp_path / "local" / "DJ Auto"
    (tmp_path / "datos.txt").write_text("D:\\Música de José\\DJ Auto\r\n", "utf-8")
    assert instalado.carpeta_elegida() == Path("D:\\Música de José\\DJ Auto")
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path / "otra"))
    assert instalado.carpeta_elegida() == tmp_path / "otra"


def test_modelos_incluidos_llegan_a_los_datos(tmp_path):
    origen, destino = tmp_path / "programa", tmp_path / "datos"
    origen.mkdir()
    (origen / "m.ckpt").write_bytes(b"pesos")
    for _ in range(2):
        instalado.sembrar_modelos(origen, destino)
    assert (destino / "m.ckpt").read_bytes() == b"pesos" and [p.name for p in destino.iterdir()] == ["m.ckpt"]
    # Desinstalar borra el programa: lo de la carpeta de datos queda
    (origen / "m.ckpt").unlink()
    assert (destino / "m.ckpt").read_bytes() == b"pesos"
