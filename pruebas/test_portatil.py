"""Biblioteca portátil: ida y vuelta exacta, archivos dañados o maliciosos, y respeto de lo hecho a mano."""

import copy
import json
import pickle
import zipfile

import numpy as np
import pytest
import soundfile as sf
from conftest import cancion_sintetica

from dj_auto import ajustes, audio, portatil
from dj_auto.analisis import capas
from dj_auto.analisis.beats import Beats
from dj_auto.config import Perfil, carpeta
from dj_auto.ficha import Biblioteca
from dj_auto.huella.cancion import preparar
from dj_auto.portatil import ErrorBiblioteca, exportar, importar

PERFIL = Perfil("basico", "final0", "cpu", 4)


def callado(*_):
    pass


def agregar(cfg, ruta, bpm, modelo="final0-viejo"):
    """Una canción analizada sin modelos: beats conocidos y capas sintéticas."""
    x, t = cancion_sintetica(np.full(71, 60 / bpm))
    archivo = carpeta(cfg, "musica") / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    sf.write(archivo, x, 44100)
    id = audio.huella_archivo(archivo)
    b = Biblioteca(carpeta(cfg, "biblioteca"))
    b.guardar(id, ruta, len(x) / 44100, modelo, Beats(t, np.arange(len(t)) % 4 == 0, 0.9, 0.9), 1.0)
    base = carpeta(cfg, "biblioteca") / id
    capas.guardar(base / "capas", np.stack([x * p for p in (0.4, 0.3, 0.2, 0.1)]))
    (base / "estructura.json").write_text(json.dumps([{"label": "intro", "start": 0.0, "end": 9.5}]), "utf-8")
    (base / "palabras.json").write_text(json.dumps([{"palabra": "canción", "inicio": 1.0, "fin": 1.5, "prob": 0.9}]), "utf-8")
    preparar(cfg, b.leer(id), PERFIL)
    return id


@pytest.fixture
def dos_pc(cfg, tmp_path, monkeypatch):
    """PC de origen con dos canciones y PC de destino vacía."""
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path / "datos"))   # sin los ajustes reales del usuario
    otra = copy.deepcopy(cfg)
    for n in ("musica", "biblioteca", "salidas"):
        otra["rutas"][n] = str(tmp_path / "otra pc ñ" / n)
    a = agregar(cfg, "Salsa/Uno - Año Nuevo.wav", 100)
    b = agregar(cfg, "Reggaetón/Dos - Prueba.wav", 92)
    return cfg, otra, a, b, tmp_path / "biblio"


def rearmar(origen, destino, cambiar):
    """Copia un .djauto dejando que `cambiar(nombre, datos)` devuelva otro (nombre, datos)."""
    with zipfile.ZipFile(origen) as z, zipfile.ZipFile(destino, "w") as s:
        for i in z.infolist():
            nombre, datos = cambiar(i.filename, z.read(i))
            s.writestr(nombre, datos)
    return destino


def test_ida_y_vuelta(dos_pc):
    cfg, otra, a, b, salida = dos_pc
    Biblioteca(carpeta(cfg, "biblioteca")).corregir(a, [{"tipo": "mover_uno", "beats": 1}], "mal")
    r = exportar(cfg, salida, avisar=callado)
    assert r["archivo"].name == "biblio.djauto" and r["canciones"] == r["con_capas"] == 2
    assert not list(salida.parent.glob("*.tmp")) and not list(salida.parent.glob(".exportar-*"))
    # La otra PC tiene una de las dos canciones, con otro nombre y en otra carpeta
    mia = carpeta(otra, "musica") / "Bailables" / "año.wav"
    mia.parent.mkdir(parents=True)
    mia.write_bytes((carpeta(cfg, "musica") / "Salsa/Uno - Año Nuevo.wav").read_bytes())
    r = importar(otra, r["archivo"], avisar=callado)
    assert (r["nuevas"], r["con_musica"], r["errores"]) == (2, 1, []) and r["sin_musica"] == ["Dos - Prueba"]
    antes, despues = (Biblioteca(carpeta(c, "biblioteca")) for c in (cfg, otra))
    # El género viaja con la canción aunque la carpeta sea otra
    assert despues.leer(a) == antes.leer(a) | {"ruta": "Bailables/año.wav", "genero": "Salsa"}
    assert despues.leer(b) == antes.leer(b) | {"genero": "Reggaetón"}
    for id in (a, b):
        x, y = (carpeta(c, "biblioteca") / id for c in (cfg, otra))
        nombres = sorted(p.relative_to(x).as_posix() for p in x.rglob("*") if p.is_file())
        assert nombres == sorted(p.relative_to(y).as_posix() for p in y.rglob("*") if p.is_file())
        for n in nombres:
            if not n.endswith(".pkl"):
                assert (x / n).read_bytes() == (y / n).read_bytes()
        for p in x.glob("*.pkl"):
            iguales(pickle.loads(p.read_bytes()), pickle.loads((y / p.name).read_bytes()))
    assert not list(carpeta(otra, "biblioteca").glob(".importar-*"))
    assert importar(otra, salida.with_suffix(".djauto"), avisar=callado)["iguales"] == 2


def iguales(a, b):
    assert type(a) is type(b)
    if isinstance(a, dict):
        assert list(a) == list(b)
        [iguales(a[k], b[k]) for k in a]
    elif isinstance(a, list):
        assert len(a) == len(b)
        [iguales(x, y) for x, y in zip(a, b)]
    elif isinstance(a, (np.ndarray, np.generic)):
        assert a.dtype == b.dtype and a.shape == b.shape and np.array_equal(a, b, equal_nan=a.dtype.kind == "f")
    else:
        assert a == b


def test_se_mezcla_sin_el_original_y_sin_modelos(dos_pc):
    """Con capas y huella importadas no hace falta la música, ni Demucs, ni recalcular."""
    cfg, otra, a, _, salida = dos_pc
    importar(otra, exportar(cfg, salida, avisar=callado)["archivo"], avisar=callado)
    base = carpeta(otra, "biblioteca") / a
    antes = {p.name for p in base.glob("*.pkl")}
    cancion, separador = preparar(otra, Biblioteca(carpeta(otra, "biblioteca")).leer(a), PERFIL)
    assert separador is None and cancion.capas.shape[0] == 4 and {p.name for p in base.glob("*.pkl")} == antes
    assert not carpeta(otra, "musica").exists()


def test_genero_y_16_bits(dos_pc):
    cfg, otra, _, b, salida = dos_pc
    with pytest.raises(ErrorBiblioteca, match="Reggaetón, Salsa"):
        exportar(cfg, salida, "Polka", avisar=callado)
    entero = exportar(cfg, salida, "reggaeton", avisar=callado)
    liviano = exportar(cfg, salida.with_name("liviana"), "REGGAETÓN", capas="16", avisar=callado)
    assert entero["canciones"] == liviano["canciones"] == 1 and liviano["bytes"] < entero["bytes"]
    importar(otra, liviano["archivo"], avisar=callado)
    assert sf.info(carpeta(otra, "biblioteca") / b / "capas" / "voz.flac").subtype == "PCM_16"
    x, y = (capas.leer(carpeta(c, "biblioteca") / b / "capas") for c in (cfg, otra))
    assert x.shape == y.shape and np.abs(x - y).max() < 2 * 1.6 / 32768


def test_sin_capas_exige_la_musica(dos_pc):
    cfg, otra, a, b, salida = dos_pc
    r = exportar(cfg, salida, capas="no", avisar=callado)
    assert r["bytes"] < 2**20
    mia = carpeta(otra, "musica") / "uno.wav"
    mia.parent.mkdir(parents=True)
    mia.write_bytes((carpeta(cfg, "musica") / "Salsa/Uno - Año Nuevo.wav").read_bytes())
    r = importar(otra, r["archivo"], avisar=callado)
    assert r["nuevas"] == 1 and "no trae capas" in r["errores"][0][1]
    assert [f["id"] for f in Biblioteca(carpeta(otra, "biblioteca")).todas()] == [a]


def test_no_pisa_lo_hecho_a_mano(dos_pc):
    cfg, otra, a, b, salida = dos_pc
    archivo = exportar(cfg, salida, avisar=callado)["archivo"]
    importar(otra, archivo, avisar=callado)
    destino, origen = Biblioteca(carpeta(otra, "biblioteca")), Biblioteca(carpeta(cfg, "biblioteca"))
    destino.corregir(a, [{"tipo": "mitad"}], "mal")
    origen.corregir(a, [{"tipo": "doble"}], None)
    origen.corregir(b, [{"tipo": "desfase", "ms": 12}], None)
    r = importar(otra, exportar(cfg, salida, avisar=callado)["archivo"], avisar=callado)
    assert destino.leer(a)["correcciones"] == [{"tipo": "mitad"}] and destino.leer(a)["veredicto"] == "mal"
    assert destino.leer(b)["correcciones"] == [{"tipo": "desfase", "ms": 12}] and r["completadas"] == 1
    # Un archivo sin correcciones no quita las que ya están
    importar(otra, archivo, avisar=callado)
    assert destino.leer(b)["correcciones"] == [{"tipo": "desfase", "ms": 12}]


@pytest.mark.parametrize("nombre", [
    "../fuera.txt", "canciones/../../fuera.txt", "C:/fuera.txt", "/fuera.txt", "canciones/0123456789abcdef/capas/../ficha.json",
    "canciones/0123456789abcdef/huella-0123456789.pkl", "canciones/0123456789abcdef/ficha.json/", "canciones\\..\\fuera.txt",
])
def test_rutas_peligrosas(dos_pc, nombre):
    cfg, otra, _, _, salida = dos_pc
    archivo = exportar(cfg, salida, "Salsa", capas="no", avisar=callado)["archivo"]
    with zipfile.ZipFile(archivo, "a") as z:
        info = zipfile.ZipInfo("x")
        info.filename = nombre   # evita que ZipInfo limpie el nombre
        z.writestr(info, b"malo")
    with pytest.raises(ErrorBiblioteca, match="ruta que no corresponde"):
        importar(otra, archivo, avisar=callado)
    assert not list(salida.parent.rglob("fuera.txt")) and not carpeta(otra, "biblioteca").exists()


def test_no_viajan_rutas_personales(dos_pc, tmp_path):
    """Una canción agregada desde otra carpeta guarda su ruta completa: al exportar sale solo el nombre."""
    cfg, otra, a, _, salida = dos_pc
    fuera = tmp_path / "Mis discos" / "Año.wav"
    fuera.parent.mkdir()
    (carpeta(cfg, "musica") / "Salsa/Uno - Año Nuevo.wav").rename(fuera)
    Biblioteca(carpeta(cfg, "biblioteca")).actualizar_ruta(a, fuera.as_posix(), "Fiesta")
    archivo = exportar(cfg, salida, "fiesta", avisar=callado)["archivo"]
    with zipfile.ZipFile(archivo) as z:
        texto = b"".join(z.read(n) for n in z.namelist() if n.endswith(".json")).decode()
    assert str(tmp_path.name) not in texto and "Mis discos" not in texto
    importar(otra, archivo, avisar=callado)
    f = Biblioteca(carpeta(otra, "biblioteca")).leer(a)
    assert (f["ruta"], f["genero"]) == ("Año.wav", "Fiesta")
    # Si esa carpeta está entre las elegidas en la otra PC, se empareja allí
    ajustes.agregar_fuentes([fuera.parent])
    assert importar(otra, archivo, avisar=callado)["con_musica"] == 1
    assert Biblioteca(carpeta(otra, "biblioteca")).leer(a)["ruta"] == fuera.resolve().as_posix()


def test_archivos_danados(dos_pc, tmp_path):
    cfg, otra, a, b, salida = dos_pc
    archivo = exportar(cfg, salida, avisar=callado)["archivo"]
    cortado = tmp_path / "cortado.djauto"
    cortado.write_bytes(archivo.read_bytes()[:-5000])
    with pytest.raises(ErrorBiblioteca, match="dañado o incompleto"):
        importar(otra, cortado, avisar=callado)
    (tmp_path / "foto.djauto").write_bytes(b"no soy un zip")
    with pytest.raises(ErrorBiblioteca, match="dañado o incompleto"):
        importar(otra, tmp_path / "foto.djauto", avisar=callado)
    with pytest.raises(ErrorBiblioteca, match="No existe"):
        importar(otra, tmp_path / "nada.djauto", avisar=callado)
    sin_lista = rearmar(archivo, tmp_path / "sin.djauto", lambda n, d: (n, b"{}" if n == "manifiesto.json" else d))
    with pytest.raises(ErrorBiblioteca, match="manifiesto está dañado"):
        importar(otra, sin_lista, avisar=callado)
    # Una capa con un byte cambiado: esa canción no entra y la otra sí
    def romper(n, d):
        return n, d[:-1] + bytes([d[-1] ^ 1]) if n == f"canciones/{a}/capas/voz.flac" else d

    r = importar(otra, rearmar(archivo, tmp_path / "roto.djauto", romper), avisar=callado)
    assert r["nuevas"] == 1 and r["errores"] == [("Uno - Año Nuevo", "capas/voz.flac está dañado")]
    assert Biblioteca(carpeta(otra, "biblioteca")).leer(a) is None and not (carpeta(otra, "biblioteca") / a / "capas").exists()
    # Con el archivo bueno se completa lo que faltó
    assert importar(otra, archivo, avisar=callado)["nuevas"] == 1


def test_ficha_ajena_no_se_cree(dos_pc, tmp_path):
    cfg, otra, a, _, salida = dos_pc
    archivo = exportar(cfg, salida, "Salsa", avisar=callado)["archivo"]
    ficha = Biblioteca(carpeta(cfg, "biblioteca")).leer(a) | {"bytes_original": None}
    for cambio in ({"ruta": "../../secreto.mp3"}, {"ruta": "D:/x.mp3"}, {"ruta": "\\\\pc\\x.mp3"}, {"bpm": float("nan")},
                   {"unos": [1]}, {"veredicto": "quizás"}, {"correcciones": [{"tipo": "raro"}]}, {"tiempos": "x"}):
        with pytest.raises((ValueError, TypeError)):
            portatil._validar_ficha(json.dumps(ficha | cambio).encode(), a, 4)
    # Un pickle disfrazado de huella no se abre
    malo = pickle.dumps({"version": 6})
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        portatil._de_npz(malo)


def test_exportar_no_deja_nada_a_medias(dos_pc, monkeypatch):
    cfg, _, _, _, salida = dos_pc
    archivo = exportar(cfg, salida, "Salsa", capas="no", avisar=callado)["archivo"]
    antes = archivo.read_bytes()

    def fallar(*_):
        raise OSError("disco lleno")

    monkeypatch.setattr(portatil, "_huellas", fallar)
    with pytest.raises(OSError):
        exportar(cfg, salida, avisar=callado)
    assert archivo.read_bytes() == antes and not list(salida.parent.glob("*.tmp"))
