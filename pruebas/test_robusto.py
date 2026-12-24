"""Lo que puede salir mal en una PC cualquiera: archivos a medias, canciones dañadas, aparatos que se van y un motor que muere."""

import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psutil
import pytest
import soundfile as sf
from conftest import FS, cancion_sintetica
from test_dj import BibliotecaFalsa
from test_portatil import PERFIL, agregar

from dj_auto import ajustes, canal, diario, ficha, portatil, proceso
from dj_auto.analisis import capas
from dj_auto.config import carpeta
from dj_auto.ficha import Biblioteca
from dj_auto.huella import cancion as mod_cancion
from dj_auto.motor import aprender, base_ritmo, gusto, salida
from dj_auto.motor.dj import DJ, Biblioteca_DJ


@pytest.fixture(autouse=True)
def datos(tmp_path, monkeypatch):
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path / "datos"))


def callado(*_):
    pass


# Votos

def test_una_linea_rota_no_borra_los_demas_votos(tmp_path):
    p = tmp_path / "votos.jsonl"
    diario.anotar(p, {"n": 1}, {"n": 2})
    with p.open("ab") as f:
        f.write(b'{"n": 3, "nota": "bue')     # se fue la luz
    assert diario.leer(p) == [{"n": 1}, {"n": 2}]
    diario.anotar(p, {"n": 4})
    assert diario.leer(p) == [{"n": 1}, {"n": 2}, {"n": 4}]
    assert b'"bue\n' in p.read_bytes()        # lo ilegible se conserva
    assert diario.leer(tmp_path / "no-existe") == []


def paso(a, b, ids=None):
    return {"a": a, "b": b, "tecnica": "eco y salida", "beats": 16, "factores": {},
            "medidas": {"separacion_ms": 3, "salto_db": 0, "voces_juntas_beats": 0}} | ({"ids": ids} if ids else {})


def test_el_dj_aprende_aunque_haya_un_voto_a_medias(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    aprender.votar_en_vivo(cfg, "fiesta", 1, paso("Uno", "Dos"), True)
    for n in ("escuchas.jsonl", "aprendizaje.jsonl"):
        with (tmp_path / "ev" / n).open("ab") as f:
            f.write(b'{"sesion": "fie')
    aprender.votar_en_vivo(cfg, "fiesta", 2, paso("Dos", "Tres"), False)
    assert [x["buena"] for x in aprender.recordar(cfg)] == [True, False]


def test_una_pareja_reservada_se_reconoce_aunque_cambie_de_nombre(cfg, tmp_path):
    cfg["rutas"]["evaluacion"] = str(tmp_path / "ev")
    (tmp_path / "ev").mkdir()
    (tmp_path / "ev" / "parejas_prueba.json").write_text(json.dumps({"parejas": [{"a": "id1", "b": "id2", "nombre_a": "Uno", "nombre_b": "Dos"}]}), "utf-8")
    aprender.votar_en_vivo(cfg, "fiesta", 1, paso("Otro nombre", "Dos", ["id1", "id2"]), True)
    aprender.votar_en_vivo(cfg, "fiesta", 2, paso("Dos", "Uno"), True)
    assert aprender.recordar(cfg) == [] and not (tmp_path / "ev" / "aprendizaje.jsonl").exists()
    assert all(x["reservada"] for x in diario.leer(tmp_path / "ev" / "escuchas.jsonl"))
    diario.anotar(tmp_path / "ev" / "escuchas.jsonl", {"sesion": "vieja", "archivo": "1-corte-en-el-uno.wav", "nota": "mala", "a": "Dos", "b": "Uno"})   # sin la marca
    assert gusto.votos(cfg) == {}
    aprender.votar_en_vivo(cfg, "fiesta", 3, paso("Uno", "Tres", ["id1", "id3"]), True)
    assert gusto.votos(cfg) == {"eco y salida": [True]}
    assert len(aprender.recordar(cfg)) == 1


# Canciones dañadas

def test_una_huella_a_medias_se_rehace_y_una_cancion_imposible_queda_marcada(cfg, monkeypatch):
    id = agregar(cfg, "Salsa/Uno - Tema.wav", 100)
    base = carpeta(cfg, "biblioteca") / id
    f = Biblioteca(carpeta(cfg, "biblioteca")).leer(id)
    guardada = next(base.glob("huella*"))
    buena = guardada.read_bytes()
    guardada.write_bytes(buena[: len(buena) // 2])
    c, _ = mod_cancion.preparar(cfg, f, PERFIL)
    assert c.huella["bpm"] == pytest.approx(100, abs=0.5) and len(guardada.read_bytes()) == len(buena) and not list(base.glob("*.tmp"))
    assert ficha.sirve(base)

    guardada.unlink()
    monkeypatch.setattr(mod_cancion, "calcular", lambda *_: 1 / 0)
    with pytest.raises(mod_cancion.ErrorCancion, match="no se pudo medir"):
        mod_cancion.preparar(cfg, f, PERFIL)
    assert not ficha.sirve(base)          # no se ofrece ni se vuelve a intentar en plena fiesta
    monkeypatch.undo()
    mod_cancion.preparar(cfg, f, PERFIL)
    assert ficha.sirve(base)


def test_si_falta_memoria_no_se_culpa_a_la_cancion(cfg, monkeypatch):
    id = agregar(cfg, "Salsa/Uno - Tema.wav", 100)
    base = carpeta(cfg, "biblioteca") / id
    next(base.glob("huella*")).unlink()

    def sin_memoria(*_):
        raise MemoryError

    monkeypatch.setattr(mod_cancion, "calcular", sin_memoria)
    with pytest.raises(MemoryError):
        mod_cancion.preparar(cfg, Biblioteca(carpeta(cfg, "biblioteca")).leer(id), PERFIL)
    assert ficha.sirve(base)


def test_sin_pulso_o_muy_corta_no_entra_a_la_fiesta(cfg):
    f = lambda id, bpm, s: {"id": id, "ruta": f"Salsa/{id}.mp3", "bpm": bpm, "duracion": s, "genero": None}
    fichas = [f("buena", 100, 200), f("sin-pulso", 0, 200), f("corta", 100, 25)]
    assert [x["id"] for x in ficha.utiles(cfg, fichas)] == ["buena"]


def simple(id, bpm=100.0):
    return SimpleNamespace(id=id, nombre=id, genero="x", huella={"bpm": bpm, "f_densidad": np.ones(8), "lufs": -14.0, "tono": (0, True)}, soltar=lambda: None)


def test_una_cancion_danada_se_aparta_y_las_demas_siguen(cfg):
    canciones = [simple(x) for x in "abcd"]

    class Bib(BibliotecaFalsa):
        def cargar(self, ficha, bpm=None):
            if ficha["id"] == "b":
                raise ValueError("dañada")
            return super().cargar(ficha, bpm)

    dj = DJ.__new__(DJ)
    avisos = []
    dj.cfg, dj.avisar, dj.bib, dj.azar, dj.historial, dj.tocadas = cfg, avisos.append, Bib(canciones), np.random.default_rng(1), [], []
    assert {dj.primera(dj.bib.fichas).id for _ in range(20)} <= {"a", "c", "d"}
    assert dj.apartadas == {"b"} and len(avisos) == 1 and "dañada" in avisos[0]
    assert all(f["id"] != "b" for f in dj.opciones(canciones[0], dj.bib.fichas))


def test_buscar_mucho_no_llena_la_memoria():
    class Pesada:
        def __init__(self, id):
            self.id, self.capas, self.usada = id, np.zeros(1), 0

        def soltar(self):
            self.__dict__.pop("capas", None)

    bib = Biblioteca_DJ.__new__(Biblioteca_DJ)
    bib.listas = {(x, "[]"): Pesada(x) for x in "abcdefgh"}
    for n, c in enumerate(bib.listas.values()):
        c.usada = n
    bib.aliviar({"a"}, 2)
    assert "".join(c.id for c in bib.listas.values() if "capas" in c.__dict__) == "agh"   # la que suena y las últimas usadas


def test_un_analisis_que_revienta_no_detiene_a_los_demas(cfg, monkeypatch):
    x, _ = cancion_sintetica(np.full(71, 0.6))
    for n in ("uno", "dos"):
        sf.write(carpeta(cfg, "musica") / f"{n}.wav", x * (0.5 if n == "uno" else 0.9), FS)
    vistas = []

    class Detector:
        def __init__(self, *_):
            pass

        def analizar(self, *_):
            vistas.append(1)
            raise IndexError("algo raro")

    monkeypatch.setattr("dj_auto.analisis.beats.DetectorBeats", Detector)
    monkeypatch.setattr("dj_auto.modelos.asegurar_beats", callado)
    r = proceso.analizar(cfg, perfil_pedido="basico", avisar=callado)
    assert len(vistas) == 2 and len(r["errores"]) == 2


# Lo que la persona ya decidió

def test_un_genero_guardado_no_lo_pisa_el_nombre_de_la_carpeta():
    previa = {"genero": "Salsa", "ruta": "/usb/uno.mp3"}
    assert proceso._genero(previa, "/usb/uno.mp3", proceso.DeCarpeta("Descargas")) is ...
    assert proceso._genero(previa, "/usb/uno.mp3", "Cumbia") == "Cumbia"          # lo escribió la persona
    assert proceso._genero(None, "/usb/uno.mp3", proceso.DeCarpeta("Descargas")) == "Descargas"
    assert proceso._genero({"genero": "Salsa", "ruta": "Mix/uno.mp3"}, "Mix/uno.mp3", None) is ...   # vino así de otra PC


def test_unos_ajustes_rotos_se_guardan_aparte():
    ajustes.agregar_fuentes([Path("C:/usb")])
    ajustes.archivo().write_text(ajustes.archivo().read_text("utf-8")[:40], "utf-8")
    roto = ajustes.archivo().read_text("utf-8")
    assert ajustes.guardar(volumen=30)["volumen"] == 30
    copia, = ajustes.archivo().parent.glob("*.roto-*.json")
    assert copia.read_text("utf-8") == roto and ajustes.leer()["volumen"] == 30


def test_nada_se_escribe_encima_de_la_musica(cfg, tmp_path):
    original = carpeta(cfg, "musica") / "Salsa" / "uno.mp3"
    original.parent.mkdir()
    original.write_bytes(b"original")
    usb = tmp_path / "usb"
    usb.mkdir()
    ajustes.agregar_fuentes([usb])
    for destino in (original, usb / "uno.mp3", usb / "otra" / ".." / "x.wav"):
        with pytest.raises(ValueError, match="música original"):
            base_ritmo.exportar(np.zeros((100, 2), np.float32), destino, ["mp3"], cfg)
    with pytest.raises(portatil.ErrorBiblioteca, match="música original"):
        portatil.exportar(cfg, original.parent / "copia.djauto", avisar=callado)
    assert original.read_bytes() == b"original" and [p.name for p in original.parent.iterdir()] == ["uno.mp3"] and not list(usb.iterdir())


# El sonido

def test_sin_aparato_espera_lo_que_haga_falta(monkeypatch):
    class SinPuerto(Exception):
        pass

    s = salida.Parlantes.__new__(salida.Parlantes)
    salida.Salida.__init__(s, {"salida": "Bluetooth"})
    intentos = []
    s.sd, s.cambio, s.abiertas = SimpleNamespace(PortAudioError=SinPuerto), salida.threading.Lock(), 1

    def reabrir():
        intentos.append(s.ajustes["salida"])
        if len(intentos) < 12:
            raise SinPuerto

    s._reabrir = reabrir
    monkeypatch.setattr(salida.time, "sleep", lambda _: None)
    s._recuperar()
    assert len(intentos) == 12 and intentos[:3] == ["Bluetooth"] * 3 and None in intentos and intentos.count("Bluetooth") > 6   # nunca olvida el elegido

    def eligen_otro(_):                      # mientras espera, la persona elige otro en Ajustes
        with s.cambio:
            s.ajustes["salida"], s.abiertas = "Parlante de la PC", 2

    intentos.clear()
    monkeypatch.setattr(salida.time, "sleep", eligen_otro)
    s._recuperar()
    assert len(intentos) == 1 and s.ajustes["salida"] == "Parlante de la PC"


@pytest.fixture
def en_disco(tmp_path):
    n = 30 * FS
    x = np.sin(np.arange(n) * 0.01)[:, None] * np.ones(2) * 0.1
    partes = np.stack([x * p for p in (0.4, 0.3, 0.2, 0.1)]).astype(np.float32)
    capas.guardar(tmp_path / "capas", partes)
    return str(tmp_path / "capas"), partes.sum(0)


def test_el_respaldo_sigue_justo_donde_iba_y_nunca_termina(en_disco):
    ruta, x = en_disco
    r = salida.Respaldo(ruta, pos=5 * FS, en=100 * FS, g=0.5, sale=25 * FS, entra=2 * FS)
    assert r.empezar(103 * FS)                       # pasaron 3 segundos desde el aviso
    y = np.concatenate([r.trozo() for _ in range(12)])
    c = len(r.sube)
    assert np.abs(y[: 17 * FS - c] - 0.5 * x[8 * FS: 25 * FS - c]).max() < 1e-5
    assert np.abs(y[17 * FS: 20 * FS] - 0.5 * x[2 * FS + c: 5 * FS + c]).max() < 1e-5    # volvió atrás
    assert len(y) > 40 * FS and np.abs(y).max() < 0.06
    assert not salida.Respaldo(ruta, pos=5 * FS, en=100 * FS, g=0.5, sale=25 * FS, entra=2 * FS).empezar(99 * FS)   # en plena mezcla


MOTOR = """
    import os, sys, time
    import numpy as np
    from dj_auto import canal
    from dj_auto.motor.salida import FS, Aparte
    canal.atar_hijos()
    s = Aparte({"latencia_s": 0.5}, muda=True, padre=int(sys.argv[2]))
    s.respaldo(capas=sys.argv[1], pos=0, en=0, g=1.0, sale=25 * FS, entra=0)
    for _ in range(10):
        s.escribir(np.zeros((FS // 10, 2), np.float32))
    print(s.p.pid, flush=True)
    if sys.argv[3] == "apaga":
        s.apagar(0.1)
        s.cerrar()
    os._exit(9)
"""


def motor(ruta, padre, como="muere"):
    """Devuelve el número del proceso del sonido, que hereda la salida de errores: por eso va a un archivo y no a un tubo."""
    with open(Path(ruta).with_name("errores.txt"), "w+", encoding="utf-8") as errores:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", textwrap.dedent(MOTOR), ruta, str(padre), como], stdout=subprocess.PIPE, stderr=errores, text=True, timeout=60)
        errores.seek(0)
        assert r.returncode == 9, errores.read()
    return int(r.stdout)


def vive(pid):
    try:
        return psutil.Process(pid).is_running()
    except psutil.NoSuchProcess:
        return False


def hasta(condicion, segundos):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite and not condicion():
        time.sleep(0.05)
    return condicion()


@pytest.mark.skipif(sys.platform != "win32", reason="los procesos se atan distinto")
def test_si_el_motor_muere_la_musica_sigue_hasta_que_otro_suene(en_disco):
    pid = motor(en_disco[0], psutil.Process().pid)
    time.sleep(2.5)                         # bastante más que la reserva
    assert vive(pid)
    canal.tomar_sonido()                    # el motor nuevo abrió su sonido
    assert hasta(lambda: not vive(pid), 6)


@pytest.mark.skipif(sys.platform != "win32", reason="los procesos se atan distinto")
def test_si_la_ventana_se_cierra_la_musica_no_queda_sonando(en_disco):
    ventana = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pid = motor(en_disco[0], ventana.pid)
    time.sleep(1.5)
    assert vive(pid)
    ventana.kill()
    ventana.wait()
    assert hasta(lambda: not vive(pid), 6)
    assert hasta(lambda: not vive(motor(en_disco[0], psutil.Process().pid, "apaga")), 6)    # parar es parar


FUGITIVO = """
    import json, sys, time
    from dj_auto.motor import salida

    class SeVa(salida.Muda):
        "Un aparato que nunca pide sonido ni vuelve."
        _reloj = _recuperar = lambda self: time.sleep(1e6)

    salida.Muda = SeVa
    salida._proceso(json.loads(sys.argv[1]))
"""


def test_si_se_va_el_aparato_se_avisa_y_el_motor_no_lo_da_por_muerto(monkeypatch):
    abrir = subprocess.Popen

    def otro(orden, **k):
        return abrir([orden[0], "-X", "utf8", "-c", textwrap.dedent(FUGITIVO), orden[-1]], **k)

    monkeypatch.setattr(salida.subprocess, "Popen", otro)
    s = salida.Aparte({"latencia_s": 0.5, "sin_aparato_s": 0.5}, muda=True)
    monkeypatch.undo()
    for _ in range(5):
        s.escribir(np.zeros((FS // 10, 2), np.float32))
    assert not s.sin_aparato and hasta(lambda: s.sin_aparato, 6) and not s.fallo
    s.p.kill()
