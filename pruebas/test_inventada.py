"""Recetas inventadas, coros del modelo y estirado en varios procesos."""

import copy

import numpy as np
import pytest
from test_motor import CFG, FS, detector, falsa, pareja  # noqa: F401

from dj_auto.huella import ganchos
from dj_auto.huella.calcular import ataques
from dj_auto.motor import estirar, medir, mezclar
from dj_auto.tecnicas import base
from dj_auto.tecnicas.inventada import cambio_real, COLA, Buscador, encuentro, esperar_poco, falta_frase


def buscador(semilla, **k):
    pa, pb = np.tile([1.0, 0.5, 0.8, 0.0], (8 + COLA, 1)), np.tile([0.9, 0.5, 0.9, 0.6], (8 + COLA, 1))
    return Buscador(pa, pb, 2.5, 2.8, 0.7, k.get("armonia", 0.7), np.random.default_rng(semilla))


def test_la_busqueda_mejora_al_azar_y_respeta_lo_fijo():
    b = buscador(1)
    v, bajo, nota = b.buscar()
    z = np.random.default_rng(9)
    azar, ba = z.integers(0, 4, (500, 4, 8 + COLA)), z.integers(0, 9, 500)
    b.fijar(azar, ba)
    assert nota > np.percentile(b.nota(azar, ba), 99)
    assert (v[2:, 8:] == 3).all() and (v[:2, -1] == 0).all() and 0 <= bajo <= 8


def test_semillas_distintas_dan_recetas_distintas():
    recetas = {(tuple(v.ravel()), bajo) for v, bajo, _ in (buscador(s).buscar() for s in range(6))}
    assert len(recetas) >= 4
    a, b = buscador(3).buscar(), buscador(3).buscar()
    assert (a[0] == b[0]).all() and a[1] == b[1]


def test_inventada_cumple_las_reglas(pareja, detector):  # noqa: F811
    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    propias = [c for c in candidatas if c.tecnica.nombre == "inventada"][:4]
    assert propias
    buenas = 0
    for c in propias:
        r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
        med = medir.medir(r, a, b, detector, CFG)
        assert med["voces_juntas_beats"] <= CFG["reglas"]["voces_juntas_beats"]
        assert med["bajos_juntos_beats"] <= CFG["reglas"]["bajos_juntos_beats"]
        assert not med["clics_en"] and r.receta["capas"]
        assert np.abs(r.a[:, r.fin + FS // 10:]).max() < 1e-4   # A se fue del todo
        buenas += not medir.reglas_rotas(med, r, CFG["reglas"])
    assert buenas == len(propias)


def test_a_termina_su_frase_sobre_el_puente(pareja):  # noqa: F811
    a, b = pareja
    h = a.huella
    beats = falta_frase(h)
    k = int(h["frag"][int(np.flatnonzero(beats > 0)[0])]) if (beats > 0).any() else None
    # Las frases sintéticas caben en 8 beats: ninguna empieza antes de un compás de 8, así que se corre una a mano
    x = h["tiempos"][h["frag"]]
    i = len(x) // 2
    otra = h | {"frases": np.array([[x[i] - 2.0, x[i] + 1.5]])}
    assert falta_frase(otra)[i] == pytest.approx(1.5 * h["bpm"] / 60, abs=0.05)
    assert falta_frase(otra)[i + 6] == 0 and (k is None or beats.max() < 8)


def test_a_sigue_cantando_si_nadie_mas_canta():
    """Queja del usuario: un rato largo sin voz al mezclar. B no canta hasta después de entrar y A callaba al empezar el puente."""
    from types import SimpleNamespace

    beat, total = FS / 2, 30 * FS
    canta = lambda *tramos: sum((np.sin(np.arange(total) * 0.05)[:, None].repeat(2, 1) * ((np.arange(total) >= p * FS) & (np.arange(total) < q * FS))[:, None] for p, q in tramos)).astype(np.float32) * 0.3
    h = {"voz_umbral": -40.0, "lufs": -14.0}
    a, b = SimpleNamespace(huella=h), SimpleNamespace(huella=h)
    va, vb = canta((0, 5.9), (6.2, 9), (9.5, 12.5), (13, 15)), canta((16.5, 25))
    prueba = lambda fines, frases_b=(16.5 * FS,): esperar_poco(a, b, va, vb, 6 * FS, [int(x * FS) for x in fines], np.array(frases_b), 6 * FS, 16 * FS, beat, CFG)
    fin, sale, entra = prueba((9, 12.5, 15))
    assert fin == int(12.5 * FS)                                  # la primera frase que deja menos de `MUDO_S` de espera, no todas
    assert sale[12 * FS, 0] == 1 and sale[13 * FS, 0] == 0 and entra[17 * FS, 0] == 1
    assert prueba((9,))[0] == 9 * FS                              # si no alcanza, lo más que se pueda
    assert prueba(())[0] == 6 * FS and prueba((9, 15), ())[0] == 6 * FS     # sin más frases, o si B es instrumental, calla donde iba a callar
    assert base.MUDO_S == 6


def test_una_frase_que_arranca_justo_antes_no_deja_muda_a_toda_la_cancion():
    """TQG con Hawái: A empezó una frase 2 beats antes del puente. Por callar esa, callaban también las cinco siguientes: 16 s sin nadie."""
    a, b = falsa("a", 96, (), 1, uno=3), falsa("b", 100, (0, 2, 4, 6), 2, uno=3)
    x, frases = a.huella["tiempos"][a.huella["frag"]], a.huella["frases"]
    arranca = ((frases[None, :, 0] + 0.06 < x[:, None]) & (x[:, None] < frases[None, :, 1] - 0.06)).any(1) & base.salida_posible(a.huella)
    candidatas, _, m = mezclar.generar(a, b, CFG)
    probadas = [c for c in candidatas if c.tecnica.nombre == "inventada" and arranca[c.i]][:3]
    assert probadas
    for c in probadas:
        r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
        de_b = int(np.argmax(np.abs(r.b[base.VOZ]).max(1) > 0.005))         # la primera palabra de B; sus pausas de después son suyas
        de_a = int(np.flatnonzero(np.abs(r.a[base.VOZ, :de_b]).max(1) > 0.005)[-1])
        assert de_a > r.inicio + 2 * r.beat and (de_b - de_a) / FS <= base.MUDO_S, r.notas


def test_la_melodia_de_b_no_tapa_a_quien_sigue_cantando():
    n = 8 + COLA
    pa, pb = np.tile([1.0, 0.5, 0.8, 1.0], (n, 1)), np.tile([0.9, 0.5, 0.9, 0.6], (n, 1))
    canta = np.r_[np.ones(5), np.zeros(n - 5)]
    suena = lambda va: np.mean([Buscador(pa, pb, 2.5, 2.8, 0.7, 0.3, np.random.default_rng(s), canta_a=canta, armonia_voz=va).buscar()[0][3, :5].mean() for s in range(12)])
    assert suena(0.1) < suena(0.85) - 0.2     # si las notas chocan con la voz de A, la melodía de B espera más


def test_las_dos_acercan_su_tempo(detector):  # noqa: F811
    """96 y 108 bpm: 12 % de diferencia. Cada una pone la mitad y el beat no se corta."""
    a, b = falsa("a", 96, (3,), 1), falsa("b", 108, (0, 2, 4, 6), 2)
    candidatas, _, m = mezclar.generar(a, b, CFG)
    c = next(c for c in candidatas if c.tecnica.nombre == "inventada")
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    med = medir.medir(r, a, b, detector, CFG)
    assert med["separacion_ms"] <= CFG["reglas"]["separacion_ms"] and not med["clics_en"]
    assert 60 * FS / r.beat == pytest.approx((96 * 108) ** 0.5, abs=0.5)
    # Los primeros 8 beats son A sin tocar, para unir la sesión sin costura
    k = int(a.huella["frag"][c.i])
    ini = int(round(a.huella["tiempos"][k - 32] * FS))
    n = int(7 * 60 / 96 * FS)
    assert np.abs(r.a[:, :n] - a.capas[:, ini: ini + n]).max() < 1e-4
    pasos = np.diff(detector.analizar(r.a.sum(0) + r.b.sum(0), FS).tiempos)
    assert pasos.max() < 1.15 * 60 / 96 and pasos.min() > 0.85 * 60 / 108


def test_la_medida_atrapa_un_desajuste_de_verdad(pareja, detector):  # noqa: F811
    a, b = pareja
    candidatas, _, m = mezclar.generar(a, b, CFG)
    c = next(c for c in candidatas if c.tecnica.nombre == "inventada")
    r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, CFG)
    assert medir.separacion(r, detector) <= CFG["reglas"]["separacion_ms"]
    for ms in (30, -30):
        n = int(ms * FS / 1000)
        otra = copy.copy(r)
        otra.b_cruda, otra.b_golpes = np.roll(r.b_cruda, n, 0), np.roll(r.b_golpes, n, 0)
        assert medir.separacion(otra, detector) > CFG["reglas"]["separacion_ms"]


def test_los_coros_del_modelo_mandan():
    h = copy.copy(falsa("a", 96, (3,), 1).huella)
    x = h["tiempos"][h["compases"]]
    corte = [0, 8, 16, 24, 32, 48, len(x) - 1]
    nombres = ["intro", "verse", "chorus", "inst", "chorus", "outro"]
    partes = [{"label": n, "start": float(x[p]) + 0.1, "end": float(x[q]) + 0.1} for n, p, q in zip(nombres, corte, corte[1:])]
    h |= ganchos.con_estructura(h, partes)
    assert [16, 24] in h["hits"][:, :2].tolist() and [32, 48] in h["hits"][:, :2].tolist()
    k = h["frag_compas"].tolist()
    corta, sale = ganchos.corta_coro(h, 0), ganchos.al_salir(h, 0)
    assert corta[k.index(20)] and corta[k.index(40)] and not corta[k.index(48)] and not corta[k.index(16)]
    assert corta[k.index(24)] and corta[k.index(32)]   # inst y coro pegados son un solo momento hit
    assert sale[k.index(40)] < sale[k.index(32)] < 0.35
    assert sale[k.index(48)] > 0.7 > sale[k.index(40)]
    assert ganchos.al_entrar(h, 0)[k.index(32)] > 0.7
    assert (h["en_seccion"][[8, 16, 32]] == 0).all()


def test_estirar_en_varios_procesos_da_lo_mismo(monkeypatch):
    if estirar._ayudantes() is None:
        pytest.skip("este equipo no usa varios procesos")
    z = np.random.default_rng(0)
    x = np.sin(2 * np.pi * 220 * np.arange(20 * FS) / FS)[None].repeat(8, 0).astype(np.float32) * 0.3
    origen = np.arange(1, 30) * FS / 2 + z.normal(0, 400, 29)
    destino = np.arange(29) * FS * 0.52
    y = estirar.deformar(x, origen, destino, 5)
    # Si un ayudante muere, el trabajo sale igual
    for p in list(estirar._equipo._processes.values()):
        p.kill()
    assert np.abs(y - estirar.deformar(x, origen, destino, 5)).max() < 1e-5
    assert estirar._equipo is None
    monkeypatch.setattr(estirar, "_ayudantes", lambda: None)
    assert np.abs(y - estirar.deformar(x, origen, destino, 5)).max() < 1e-5
    assert y.shape[1] == int(round(destino[-1]))


def test_vigilante_detiene_y_deja_pasar(monkeypatch, tmp_path):
    import sys
    import time

    import psutil

    sys.path.insert(0, "herramientas")
    import vigilar

    bien = lambda: (10**6, 0, 0)

    def corre(codigo: str) -> tuple[int, float]:
        monkeypatch.setattr(sys, "argv", ["v", sys.executable, "-c", codigo])
        t0 = time.monotonic()
        return vigilar.main(), time.monotonic() - t0

    monkeypatch.setattr(vigilar, "RAM_LIBRE_GB", 0.0)
    monkeypatch.setattr(vigilar, "RAM_MINIMA_GB", 0.0)
    monkeypatch.setattr(vigilar, "tarjeta", bien)
    monkeypatch.setattr(vigilar, "RAM_PARA_EMPEZAR_GB", 0.0)
    monkeypatch.setenv("DJ_AUTO_TURNO", "1")   # aquí se prueba el corte; el turno tiene su propia prueba
    assert corre("print(1)")[0] == 0
    # Un programa que abre un hijo: los dos deben morir, y pronto
    nota = tmp_path / "hijo.txt"
    largo = ("import subprocess, sys, time, pathlib; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
             f"pathlib.Path({str(nota)!r}).write_text(str(p.pid)); time.sleep(60)")
    with monkeypatch.context() as c:
        c.setattr(vigilar, "RAM_LIBRE_GB", 10.0**6)
        codigo, tardo = corre(largo)
    assert codigo == 3 and tardo < 8
    time.sleep(0.3)
    assert not nota.exists() or not psutil.pid_exists(int(nota.read_text()))
    # Poca memoria de video
    with monkeypatch.context() as c:
        c.setattr(vigilar, "tarjeta", lambda: (100, 50, 50))
        codigo, tardo = corre(largo)
    assert codigo == 3 and tardo < 8
    # La tarjeta contestaba y deja de hacerlo
    with monkeypatch.context() as c:
        respuestas = iter([bien()])
        c.setattr(vigilar, "tarjeta", lambda: next(respuestas, None))
        c.setattr(vigilar, "SIN_RESPUESTA_S", 1.5)
        codigo, tardo = corre(largo)
    assert codigo == 3 and tardo < 8


def test_vigilante_espera_turno_y_memoria(monkeypatch, tmp_path):
    import os
    import sys
    import threading
    import time

    sys.path.insert(0, "herramientas")
    import vigilar

    monkeypatch.setattr(vigilar.tempfile, "gettempdir", lambda: str(tmp_path))   # un turno propio de esta prueba
    monkeypatch.delenv("DJ_AUTO_TURNO", raising=False)
    primero = vigilar.turno()
    assert os.environ["DJ_AUTO_TURNO"] == "1" and vigilar.turno() is None   # lo que abre el primero no se espera a sí mismo
    monkeypatch.delenv("DJ_AUTO_TURNO")
    threading.Timer(1.2, primero.close).start()
    t0 = time.monotonic()
    segundo = vigilar.turno()
    assert 1.0 < time.monotonic() - t0 < 6
    segundo.close()
    assert vigilar.espacio(0.0) and not vigilar.espacio(10.0**6, 0.0)


def test_la_medida_no_se_aprueba_sola():
    """Un golpe suave de aguda 30 ms antes del bombo engaña al ataque; la segunda cuenta no confirma y no se corrige."""
    t = np.arange(1, 40) * 0.5
    def bateria(adorno):
        x = np.zeros((21 * FS, 2), np.float32)
        n = np.arange(int(0.08 * FS))
        bombo = np.sin(2 * np.pi * 60 * n / FS) * np.exp(-n / (0.03 * FS))
        aguda = np.random.default_rng(1).normal(0, 0.15, int(0.03 * FS))
        for s in t:
            p = int(s * FS)
            x[p: p + len(n)] += bombo[:, None]
            if adorno:
                q = p - int(0.03 * FS)
                x[q: q + len(aguda)] += aguda[:, None]
        return x
    a, b = bateria(False), bateria(True)
    assert ataques(b, t)[0] < -0.02   # la medida principal sí cae en la trampa
    assert abs(medir.confirmar(a, b, t, t)) < 0.006
    assert medir.confirmar(a, a, t, t - 0.02) == pytest.approx(0.02, abs=0.004)

    class Falso:
        def analizar(self, x, fs):
            return type("R", (), {"tiempos": t})

    m = medir.Mezcla(a=None, b=None, a_cruda=a, b_cruda=b, inicio=0, entrada=0, fin=len(a), beat=0.5 * FS,
                     juntas=(0, len(a)), a_golpes=a, b_golpes=b)
    detalle = {}
    assert medir.separacion(m, Falso(), detalle) < 1 and not detalle["ritmo"]["corregida"]


def test_cambio_de_velocidad_real():
    x = np.arange(33) * 100.0
    assert cambio_real(x, x) == 0
    y = np.r_[0, np.cumsum(np.r_[np.full(16, 100.0), np.full(16, 90.0)])]
    assert cambio_real(x, y) == pytest.approx(1 / 0.9 - 1)


def test_justo_en_el_limite_el_redondeo_no_decide():
    """96 contra 100 es 4 % exacto. Según en qué beat se midiera, a veces A quedaba igual y a veces cambiaba de tempo antes del puente."""
    limite = CFG["motor"]["solo_b"]
    assert (encuentro(np.array([-limite - 1e-14, -limite + 1e-14, limite + 1e-14]), limite) == 1).all()
    assert encuentro(np.array([-limite - 0.002]), limite)[0] > 1
