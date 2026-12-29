"""Los trabajos largos de la ventana: ida y vuelta real entre dos carpetas de datos, cancelar, y edits y descargas con dobles."""

import json
import os
import re
import subprocess
import sys
import time

import psutil
import pytest
from test_portatil import agregar as cancion_lista

from dj_auto import config, modelos
from dj_auto.app import tareas
from dj_auto.app.ventana import textos
from dj_auto.ficha import Biblioteca

DEMORA = "import time; from dj_auto import portatil; real = portatil._huellas; portatil._huellas = lambda b: (time.sleep(1.5), real(b))[1]\n"


class Tarea:
    """Un trabajo en su propio proceso, con sus datos en `datos`."""

    def __init__(self, datos, antes="", **pedido):
        codigo = antes + "from dj_auto.app.tareas import correr; correr()"
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", "-c", codigo], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", env=os.environ | {"DJ_AUTO_DATOS": str(datos)})
        self.decir(json.dumps(pedido))

    def decir(self, linea):
        self.p.stdin.write(linea + "\n")
        self.p.stdin.flush()

    def leer(self, evento):
        for linea in self.p.stdout:
            x = json.loads(linea)
            if x["evento"] == evento:
                return x
        raise AssertionError(f"terminó sin {evento}")

    def fin(self):
        x = self.leer("fin")
        assert self.p.wait(10) == 0
        return x


@pytest.fixture
def dos(tmp_path, monkeypatch):
    """Dos carpetas de datos; la primera con dos canciones listas."""
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path / "una ñ"))
    cfg = config.cargar()
    cancion_lista(cfg, "Salsa/Uno - Año Nuevo.wav", 100)
    cancion_lista(cfg, "Reggaetón/Dos - Prueba.wav", 92)
    (tmp_path / "otra").mkdir()
    return tmp_path / "una ñ", tmp_path / "otra", tmp_path / "fiesta.djauto"


def test_llevar_y_traer_en_su_propio_proceso(dos):
    una, otra, archivo = dos
    t = Tarea(una, orden="exportar", archivo=str(archivo), genero=None, capas="24")
    primero = t.leer("progreso")
    assert primero["total"] == 2 and primero["bytes"] > 0
    p = psutil.Process(t.p.pid)
    vivos = [x for x in (p, *p.children(recursive=True)) if x.is_running()]
    assert not vivos or getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 10) in {x.nice() for x in vivos}      # cede el paso a la música
    r = t.fin()
    assert (r["motivo"], r["canciones"], r["con_capas"]) == ("listo", 2, 2) and archivo.stat().st_size == r["bytes"]
    t = Tarea(otra, orden="importar", archivo=str(archivo))
    x = t.leer("progreso"), t.leer("progreso")
    assert [y["n"] for y in x] == [0, 1] and x[1]["entro"] and x[1]["total"] == 2
    r = t.fin()
    assert (r["motivo"], r["nuevas"], r["sin_musica"], r["errores"]) == ("listo", 2, 2, [])
    assert len(Biblioteca(otra / "biblioteca").todas()) == 2
    r = Tarea(otra, orden="importar", archivo=str(una / "ajustes.json")).fin()
    assert r["motivo"] == "fallo" and "No existe" in r["texto"]


def test_cancelar_no_deja_restos(dos):
    una, _, archivo = dos
    t = Tarea(una, DEMORA, orden="exportar", archivo=str(archivo), genero=None, capas="24")
    t.leer("progreso")
    antes = time.perf_counter()
    t.decir("{}")
    assert t.fin()["motivo"] == "cancelado" and time.perf_counter() - antes < 10
    assert not [x.name for x in archivo.parent.iterdir() if "djauto" in x.name or "exportar" in x.name]
    # Si la ventana desaparece, su entrada se cierra y pasa lo mismo
    t = Tarea(una, DEMORA, orden="exportar", archivo=str(archivo), genero=None, capas="24")
    t.leer("progreso")
    t.p.stdin.close()
    assert t.fin()["motivo"] == "cancelado" and not archivo.exists()


def test_no_escribe_en_musica_y_avisa_si_no_cabe(dos, monkeypatch):
    cfg = config.cargar()
    with pytest.raises(tareas.Fallo, match="solo va tu música"):
        tareas.exportar(cfg, lambda *a, **d: None, str(config.carpeta(cfg, "musica") / "x.djauto"))
    monkeypatch.setattr(tareas.shutil, "disk_usage", lambda p: type("D", (), {"free": 10})())
    with pytest.raises(tareas.Fallo, match="No alcanza el espacio"):
        tareas.exportar(cfg, lambda *a, **d: None, str(dos[2]))
    assert not dos[2].exists()


def test_edit_pasa_lo_pedido_y_explica_lo_que_no_entro(dos, monkeypatch):
    from dj_auto.motor import base_ritmo

    cfg, pedidos, dichos = config.cargar(), [], []
    a, b = (f["id"] for f in Biblioteca(config.carpeta(cfg, "biblioteca")).lista())

    def doble(cfg, ritmo, canciones, semilla, salida, avisar):
        pedidos.append((ritmo, canciones, semilla, salida))
        if ritmo == "salsa":
            raise base_ritmo.ErrorEdit("No queda ninguna canción y hacen falta 2 para un edit", [{"nombre": "x", "motivo": "no se le encontró un coro"}])
        avisar("Base: Rakata, 8 compases a 95.0 BPM")
        avisar("  Uno - Año Nuevo: coro de 16 compases, a 4 ms de la base")
        return "e.wav", {"archivos": ["e.wav"], "duracion_s": 90, "base": {"nombre": "Rakata"}, "canciones": [{"nombre": "Uno"}], "descartadas": [], "aviso": ""}

    monkeypatch.setattr(base_ritmo, "crear_edit", doble)
    decir = lambda evento, **d: dichos.append((evento, d.get("n"), d.get("cancion")))
    assert tareas.edit(cfg, decir, "dembow", [a, b], 2)["canciones"] == ["Uno"]
    assert pedidos[0] == ("dembow", [a, b], 2, None) and dichos == [("progreso", 0, ""), ("progreso", 1, "Uno - Año Nuevo")]
    tareas.edit(cfg, decir, a, [a, b])
    assert a not in pedidos[1][3].name and pedidos[1][3].name.endswith("__s1.wav")     # el archivo lleva títulos, no identificadores
    with pytest.raises(tareas.Fallo) as e:
        tareas.edit(cfg, decir, "salsa", [a, b])
    assert e.value.datos["descartadas"][0]["nombre"] == "x"


def test_cada_motivo_del_edit_tiene_palabras_simples():
    codigo = (config.RAIZ / "src" / "dj_auto" / "motor" / "base_ritmo.py").read_text("utf-8")
    motivos = re.findall(r'motivos\.add\(f?"(.+?)"\)', codigo) + re.findall(r'fuera\([\w.]+(?:\(.*?\)\.stem)?, f?"(.+?)"\)', codigo) + \
        re.findall(r'or "(no se le encontró .+?)"', codigo) + re.findall(r'return f?"(sus golpes .+?)"', codigo) + re.findall(r'else "(no se pudo medir .+?)"', codigo)
    assert len(motivos) >= 8
    for m in (re.sub(r"\{.+?\}", "12", m) for m in motivos):
        claro = textos.descarte(m)
        assert claro != m and not re.search(r"BPM|ms|%|tempo|compás", claro), m
    assert textos.descarte("en su coro habría que cambiarle el tempo 9 %; ningún coro empieza y termina con frases completas").count(";") == 1


def test_mejoras_sin_descargar_nada(monkeypatch, tmp_path):
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path))
    monkeypatch.setattr(modelos, "_abrir", lambda *a: pytest.fail("quiso usar internet"))
    monkeypatch.setattr(modelos, "tarjeta", lambda: None)
    cfg, dichos = config.cargar(), []
    decir = lambda evento, **d: dichos.append((evento, d))
    assert tareas.mejoras(cfg, decir)["estado"]["tarjeta"] is None
    with pytest.raises(tareas.Fallo, match="NVIDIA"):
        tareas.instalar(cfg, decir, "cuda")

    def doble(carpeta, avisar, paso):
        avisar(modelos.AVISOS["demucs"])
        avisar("Descargando x")
        for n in range(1000):
            paso(n, 1000)

    monkeypatch.setattr(modelos, "asegurar_demucs", doble)
    dichos.clear()
    assert tareas.instalar(cfg, decir, "demucs") == {"cual": "demucs"}
    assert dichos[0] == ("detalle", {"texto": "Descargando x"}) and len(dichos) == 101     # un aviso por cada 1 %, no por cada trozo


def test_aprender_de_djs_no_descarga_nada_por_su_cuenta(monkeypatch):
    monkeypatch.setattr(modelos, "estado", lambda cfg: {"demucs": False})
    with pytest.raises(tareas.Fallo, match="Separar voz e instrumentos"):
        tareas.maestros(config.cargar(), lambda *_, **__: None, ["C:/x/boda.mp3"])


def test_aprender_de_djs_sin_canciones_listas_dice_que_falta(tmp_path, monkeypatch):
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path))
    monkeypatch.setattr(modelos, "estado", lambda cfg: {"demucs": True})
    (tmp_path / "boda.mp3").write_bytes(b"x")
    with pytest.raises(tareas.Fallo, match="Primero agrega música"):
        tareas.maestros(config.cargar(), lambda *_, **__: None, [str(tmp_path / "boda.mp3")])
