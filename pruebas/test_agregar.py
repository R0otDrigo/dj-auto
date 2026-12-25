"""Preparar mucha música por tandas: en qué orden va, cambiar de idea a mitad de camino y no leer dos veces lo mismo."""

import os
from pathlib import Path

import pytest

from dj_auto import audio
from dj_auto.app.agregar import Cola, Conocidos
from dj_auto.proceso import DeCarpeta, genero_de


def musica(**cuantas):
    return [(Path(f"{g}/{n}.mp3"), f"{g}/{n}.mp3", None) for g, k in cuantas.items() for n in range(k)]


def van(cola, n=None):
    r = []
    for x in cola:
        r.append(genero_de(x))
        if n and len(r) == n:
            break
    return r


def test_de_a_pocas_de_cada_genero():
    cola = Cola(musica(Cumbia=100, Salsa=60, Rock=4), [], 5)
    r = van(cola)
    assert len(r) == 164 == len(cola)
    assert r[:14] == ["Cumbia"] * 5 + ["Salsa"] * 5 + ["Rock"] * 4        # a las 14 ya se puede tocar cualquiera, no a las 164
    assert r[14:24] == ["Cumbia"] * 5 + ["Salsa"] * 5
    # Lo que ya estaba listo cuenta: va primero el género que no tiene ninguna
    assert van(Cola(musica(Cumbia=20, Salsa=20), musica(Cumbia=12), 5), 10) == ["Salsa"] * 10


def test_el_genero_elegido_y_cambiar_de_idea():
    cola = Cola(musica(Cumbia=10, Reggaetón=6, Salsa=10), [], 5, "reggaeton")      # sin tilde también vale
    r = van(cola, 3)
    assert r == ["Reggaetón"] * 3
    cola.oir(['{"orden": "primero", "genero": "Salsa"}\n', 'basura\n', '{"orden": "cuantas"}\n', '[1]\n'])     # lo raro no detiene nada
    assert van(cola, 10) == ["Salsa"] * 10
    assert set(van(cola)) == {"Cumbia", "Reggaetón"} and cola.dadas == 26
    assert {x["genero"]: (x["faltan"], x["listas"]) for x in cola.generos()} == {"Cumbia": (0, 10), "Reggaetón": (0, 6), "Salsa": (0, 10)}


def test_solo_una_tanda():
    cola = Cola(musica(Cumbia=100), [], 5, cuantas=10)
    assert len(cola) == 10 and len(van(cola, 4)) == 4
    cola.oir(['{"orden": "cuantas", "n": 25}\n'])       # 25 más desde ahora
    assert len(cola) == 29 and len(van(cola)) == 25 and cola.total - cola.dadas == 71
    cola.oir(['{"orden": "cuantas", "n": 0}\n'])
    assert len(cola) == 100 and len(van(cola)) == 71


def test_lo_recien_elegido_va_primero():
    nuevas = [(Path(f"D:/usb/{n}.mp3"), f"D:/usb/{n}.mp3", DeCarpeta("Cumbia")) for n in range(3)]
    cola = Cola(musica(Salsa=10, Cumbia=10) + nuevas, musica(Cumbia=30), 5, recien=lambda x: x[1].startswith("D:"))
    r = [x[1] for x in cola]
    assert all(x.startswith("D:") for x in r[:3]) and r[3].startswith("Salsa")


def test_las_que_fallaron_no_atascan_a_las_demas(tmp_path):
    """Con 10 archivos dañados y "10 canciones", cada búsqueda intentaba otra vez los mismos 10."""
    archivos = [tmp_path / f"{n}.mp3" for n in range(4)]
    for n, a in enumerate(archivos):
        a.write_bytes(bytes([n]))

    def una_vez(malas, cuantas=2):
        c = Conocidos(tmp_path)
        for a in archivos:
            c.id(a)
        cola = Cola([(a, f"{'Salsa' if a in archivos[:2] else 'Rock'}/{a.name}", None) for a in archivos], [], 1, cuantas=cuantas, fallo=lambda x: c.fallo(x[0]))
        van = [x[0] for x in cola]
        c.anotar(van, [a for a in van if a in malas])
        return van

    malas = archivos[:2]
    una_vez(malas, 4)
    assert set(una_vez(malas)) == set(archivos[2:])                 # primero las que nunca fallaron
    assert una_vez(malas, 4)[2:] == malas                           # las otras siguen teniendo su turno
    archivos[0].write_bytes(b"arreglada")                           # cambió el archivo: vuelve a empezar de cero
    assert archivos[1] == una_vez([], 4)[-1]
    assert not any(Conocidos(tmp_path).antes[str(a.resolve())][3:] for a in archivos)      # esta vez salió bien: se olvida


def test_un_archivo_que_no_cambio_no_se_lee_otra_vez(tmp_path, monkeypatch):
    a, b, leidos, real = tmp_path / "a.mp3", tmp_path / "b.mp3", [], audio.huella_archivo
    a.write_bytes(b"uno"), b.write_bytes(b"dos")
    monkeypatch.setattr(audio, "huella_archivo", lambda r: leidos.append(r.name) or real(r))

    def revisar():
        c = Conocidos(tmp_path)
        r = [c.id(a), c.id(b)]
        c.guardar()
        return r

    primero = revisar()
    assert revisar() == primero and leidos == ["a.mp3", "b.mp3"]
    b.write_bytes(b"tre")                                   # mismo tamaño, otra fecha
    os.utime(b, ns=(1, 1))
    assert revisar()[1] != primero[1] and leidos == ["a.mp3", "b.mp3", "b.mp3"]
    (tmp_path / "archivos.json").write_text("{roto", "utf-8")
    assert revisar()[0] == primero[0]
    with pytest.raises(OSError):
        Conocidos(tmp_path).id(tmp_path / "no-esta.mp3")
