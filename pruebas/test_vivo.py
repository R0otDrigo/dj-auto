"""DJ en vivo sin parlantes: una salida simulada con el reloj acelerado guarda lo que habría sonado."""

import copy
import io
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import FS
from test_dj import BibliotecaFalsa
from test_motor import CFG, detector, falsa  # noqa: F401

from dj_auto.motor.dj import DJ
from dj_auto.motor.vivo import AJUSTES, Linea, Plan, Tramo, Vivo, atender, preparar_tramo

VELOCIDAD = 6    # segundos de música por segundo real: el cálculo parece 6 veces más lento
PICO = CFG["motor"]["pico_maximo"]


class SalidaSimulada:
    def __init__(self, velocidad=VELOCIDAD):
        self.velocidad, self.bloques, self.t0, self.muestras, self.cerrada = velocidad, [], None, 0, False

    def escribir(self, x):
        self.t0 = self.t0 or time.perf_counter()
        self.bloques.append(x)
        self.muestras += len(x)
        espera = self.t0 + self.muestras / FS / self.velocidad - time.perf_counter()
        if espera > 0:
            time.sleep(espera)

    def cerrar(self):
        self.cerrada = True


class BibliotecaViva(BibliotecaFalsa):
    def pedir(self, texto):
        try:
            return super().pedir(texto)
        except StopIteration:
            raise ValueError(f"'{texto}' coincide con 0 canciones") from None


@pytest.fixture(scope="module")
def canciones():
    cs = [falsa("a", 96, (3,), 1), falsa("b", 100, (0, 2, 4, 6), 2), falsa("c", 98, (1, 5), 3), falsa("d", 97, (2, 4), 4)]
    for c, g in zip(cs, "xxxy"):
        c.genero = g
    return cs


def armar(canciones, detector, avisos):  # noqa: F811
    cfg = copy.deepcopy(CFG)
    cfg["dj"] |= {"minimo_s": 30, "maximo_s": 70, "resto_b_s": 60, "opciones": 1, "ritmo": None}
    dj = DJ.__new__(DJ)
    dj.cfg, dj.detector, dj.avisar, dj.bib = cfg, detector, avisos.append, BibliotecaViva(canciones)
    dj.azar, dj.historial, dj.tocadas, dj.rechazos = np.random.default_rng(1), [], [], 0
    return Vivo(dj, SalidaSimulada(), avisos.append)


def esperar(condicion, segundos):
    limite = time.perf_counter() + segundos
    while time.perf_counter() < limite:
        if condicion():
            return True
        time.sleep(0.02)
    return False


def cerrar(vivo):
    vivo.salir()
    vivo.toca.join(20)
    vivo.calcula.join(60)
    assert not vivo.toca.is_alive() and not vivo.calcula.is_alive() and vivo.salida.cerrada
    return np.concatenate(vivo.salida.bloques)


def sin_huecos_ni_golpes(x, final_s=AJUSTES["salida_suave_s"]):
    assert np.isfinite(x).all() and np.abs(x).max() <= PICO + 1e-4
    salto = np.abs(np.diff(x.mean(1)))
    assert salto.max() < 3 * np.percentile(salto, 99.99)
    bloques = np.sqrt((x[: len(x) // FS * FS].reshape(-1, FS, 2) ** 2).mean((1, 2)))
    assert bloques[: -int(final_s) - 1].min() > 0.05 * np.median(bloques)


# La línea sola, con señales simples para comprobar cada muestra


def tono(segundos, volumen=0.5):
    return np.full((int(segundos * FS), 2), volumen, np.float32)


def linea(tramo, **ajustes):
    return Linea(tramo, AJUSTES | {"subida_db_s": 0.0} | ajustes)


def test_la_transicion_se_une_con_precision_de_muestra():
    azar = np.random.default_rng(1)
    a, trozo, b = (azar.uniform(-0.5, 0.5, (int(s * FS), 2)).astype(np.float32) for s in (30, 5, 30))
    ta, tb = Tramo(a, 1.0, len(a) - 600, 600, a[:600]), Tramo(b, 1.0, len(b) - 600, 600, b[:600])
    lin, origen = linea(ta), 10 * FS + 123
    assert lin.programar(ta, Plan(SimpleNamespace(origen=origen), trozo, 1.0, tb, 777, 1.0))
    x = np.concatenate([lin.leer(n) for n in [2048] * 400 + [777, 1, 5000]])
    esperado = np.concatenate([a[:origen], trozo, b[777:]])[: len(x)]
    assert len(x) > origen + len(trozo) + FS and np.array_equal(x, esperado)
    assert lin.tomar_empezado().inicio == origen and lin.tomar_empezado() is None


def test_un_plan_tarde_se_rechaza_y_uno_nuevo_reemplaza_al_anterior():
    ta, tb = (Tramo(tono(60), 1.0, 59 * FS, 600, tono(1)[:600]) for _ in range(2))
    lin = linea(ta)
    plan = lambda s: Plan(SimpleNamespace(origen=int(s * FS)), tono(5), 1.0, tb, 0, 1.0)
    lin.leer(10 * FS)
    assert not lin.programar(ta, plan(9)) and not lin.programar(ta, plan(11)) and lin.plan is None
    assert lin.programar(ta, plan(30)) and lin.programar(ta, plan(20)) and lin.falta_plan() == 10
    assert not lin.programar(tb, plan(40))   # calculado para otra canción
    lin.leer(11 * FS)
    assert lin.tomar_empezado().paso.origen == 20 * FS


def test_una_transicion_tardia_suena_en_la_segunda_pasada():
    azar = np.random.default_rng(5)
    a, trozo, b = (azar.uniform(-0.5, 0.5, (int(s * FS), 2)).astype(np.float32) for s in (60, 5, 30))
    entra, sale = 10 * FS, 50 * FS
    ta, tb = Tramo(a, 1.0, sale, entra, a[sale: sale + 600]), Tramo(b, 1.0, len(b) - 600, 600, b[:600])
    lin, origen = linea(ta), 20 * FS
    plan = lambda s: Plan(SimpleNamespace(origen=int(s * FS)), trozo, 1.0, tb, 777, 1.0)
    x = [lin.leer(30 * FS)]
    assert not lin.programar(ta, plan(20)) and not lin.programar(ta, plan(11), True)   # el 11 queda pegado a la vuelta
    assert lin.programar(ta, plan(20), True) and lin.falta_plan() == pytest.approx(30, abs=0.1)
    x += [lin.leer(2048) for _ in range(900)]
    x = np.concatenate(x)
    esperado = np.concatenate([a[:sale], a[sale: sale + 600], a[entra:origen], trozo, b[777:]])[: len(x)]
    assert np.array_equal(x[: len(esperado)], esperado) and lin.vueltas == 1


def test_el_tope_de_volumen_baja_sin_saltos():
    ta, tb = (Tramo(tono(60), 1.0, 59 * FS, 600, tono(1)[:600]) for _ in range(2))
    lin = linea(ta, subida_db_s=0.1)
    lin.programar(ta, Plan(SimpleNamespace(origen=20 * FS), tono(5, 1.5), PICO / 1.5, tb, 0, 1.0))
    x = np.concatenate([lin.leer(2048) for _ in range(900)])[:, 0]
    assert np.abs(x).max() <= PICO + 1e-5
    assert np.array_equal(x[: 7 * FS], tono(7)[:, 0])
    volumen = x / np.concatenate([tono(20), tono(5, 1.5), tono(60)])[: len(x), 0]
    assert np.abs(np.diff(volumen)).max() < 1e-4 and volumen.min() == pytest.approx(PICO / 1.5, rel=1e-3)
    assert volumen[-1] > volumen[25 * FS] + 0.01   # se recupera despacio


def test_sin_calculo_la_cancion_vuelve_atras_a_tiempo(canciones, detector):  # noqa: F811
    c = canciones[0]
    t = preparar_tramo(c, 1.0, PICO)
    lin = linea(t)
    x = lin.leer(int(420 * FS))   # la canción dura unos 167 s
    assert lin.vueltas >= 2 and lin.entregado == len(x)
    sin_huecos_ni_golpes(x, 0)
    pasos = np.diff(detector.analizar(x, FS).tiempos)
    medio = np.median(pasos)
    assert (np.abs(pasos - medio) < 0.08 * medio).mean() > 0.97


def test_salir_apaga_suave_y_termina():
    lin = linea(Tramo(tono(60), 1.0, 59 * FS, 600, tono(1)[:600]))
    lin.leer(FS)
    lin.terminar(2)
    x = lin.leer(2 * FS)[:, 0]
    assert x[0] == 0.5 and x[-1] < 1e-6 and (np.diff(x) <= 1e-7).all() and lin.leer(10) is None


# Todo junto, con el motor de verdad


def test_en_vivo_encadena_atiende_un_pedido_y_no_calla(canciones, detector):  # noqa: F811
    avisos = []
    vivo = armar(canciones, detector, avisos)
    vivo.empezar("x")
    try:
        assert esperar(lambda: vivo.linea.entregado > 15 * FS, 20)
        assert not vivo.pedir("no existe") and vivo.pedir("y")
        pedidos = lambda: [p for p in list(vivo.pasos) if p["pedido"]]
        assert esperar(lambda: pedidos() and vivo.pasos[-1] is not pedidos()[0], 200), avisos
        assert esperar(lambda: vivo.linea.donde()[3] == 0, 30)
    finally:
        x = cerrar(vivo)
    sin_huecos_ni_golpes(x)
    assert any("No se puede pedir" in a for a in avisos)
    por_nombre = {c.nombre: c for c in canciones}
    p = pedidos()
    assert len(p) == 1 and por_nombre[p[0]["b"]].genero == "y" and p[0]["pedido"]["espera_s"] >= 0
    # El orden es una cadena: cada una sale de la que entró antes, y sus tiempos avanzan
    assert all(q["a"] == p["b"] and q["en_sesion"][0] > p["en_sesion"][1] for p, q in zip(vivo.pasos, vivo.pasos[1:]))
    assert vivo.dj.tocadas == [vivo.pasos[0]["a"]] + [p["b"] for p in vivo.pasos]
    pasos = np.diff(detector.analizar(x[: -8 * FS], FS).tiempos)
    medio = np.median(pasos)
    assert (np.abs(pasos - medio) < 0.08 * medio).mean() > 0.97


def test_calculo_lento_o_roto_no_calla_la_musica(canciones, detector):  # noqa: F811
    """El primer cálculo falla y el segundo tarda más que la canción entera."""
    avisos, veces = [], []
    vivo = armar(canciones, detector, avisos)
    vivo.salida.velocidad = 20
    original = vivo.dj.buscar_paso

    def lento(*a, **k):
        veces.append(1)
        if len(veces) == 1:
            raise RuntimeError("fallo a propósito")
        if len(veces) == 2:
            time.sleep(200 / vivo.salida.velocidad)
        return original(*a, **k)

    vivo.dj.buscar_paso = lento
    vivo.empezar("a")
    try:
        assert esperar(lambda: vivo.linea.vueltas >= 1, 30)
        assert not vivo.pasos
        vivo.salida.t0, vivo.salida.muestras, vivo.salida.velocidad = time.perf_counter(), 0, VELOCIDAD
        assert esperar(lambda: vivo.pasos, 200), avisos
        assert esperar(lambda: vivo.linea.donde()[3] == 0, 30)
    finally:
        x = cerrar(vivo)
    assert any("Falló el cálculo" in a for a in avisos)
    sin_huecos_ni_golpes(x)


def sin_motor():
    """Un DJ de mentira: cada prueba dice qué encuentra al buscar. Devuelve también cómo se arma un paso que sale en el segundo `s`."""
    base = np.random.default_rng(3).uniform(-0.3, 0.3, (4, 200 * FS, 2)).astype(np.float32) / 2
    huella = {"tiempos": np.arange(1, 390) * 0.5, "unos": np.arange(389) % 4 == 0, "bpm": 120.0, "duracion": 200.0, "lufs": -14.0}
    a, b = (SimpleNamespace(id=n, nombre=n, genero="x", capas=base, huella=huella) for n in "ab")
    dj = DJ.__new__(DJ)
    dj.cfg, dj.avisar, dj.historial, dj.tocadas = copy.deepcopy(CFG), lambda *_: None, [], []
    dj.bib = BibliotecaViva([a, b])
    cand = SimpleNamespace(tecnica=SimpleNamespace(nombre="t", descripcion=""), largo=8, i=0, j=0, puntaje=1.0, factores={}, motivo="", tipo="hit",
                           medidas={"inicio": 0, "entrada": FS, "fin": 2 * FS})
    huella["frag"] = np.arange(0, 380, 8)
    paso = lambda s: SimpleNamespace(b=b, candidata=cand, origen=int(s * FS), union=5 * FS, sigue=10 * FS, audio=np.zeros((7 * FS, 2), np.float32))
    return dj, paso


def test_siguiente_adelanta_el_cambio():
    """Que la orden llegue a la búsqueda y reemplace al plan lejano."""
    dj, paso = sin_motor()
    vivo = Vivo(dj, SalidaSimulada(20), lambda *_: None)
    dj.paso_normal = lambda e, normal, tope: paso(150)
    dj.paso_pedido = lambda e, fichas, desde, tope: paso(desde)
    vivo.empezar("a")
    assert esperar(lambda: vivo.linea.plan, 10)
    consola, orden = io.StringIO("siguiente\n"), threading.Event()
    atender(SimpleNamespace(siguiente=lambda: (vivo.siguiente(), orden.set()), salir=lambda: None), consola)
    assert orden.is_set() and esperar(lambda: vivo.pasos, 10)
    assert vivo.pasos[0]["en_sesion"][0] < 60
    cerrar(vivo)


def test_si_falla_el_registro_de_un_cambio_el_dj_sigue_mezclando():
    dj, paso = sin_motor()
    vivo, avanzar, veces = Vivo(dj, SalidaSimulada(20), lambda *_: None), dj.avanzar, []
    dj.paso_normal = lambda e, normal, tope: paso(max(40, normal[0]))

    def falla_una(*a):
        veces.append(1)
        if len(veces) == 1:
            raise KeyError("medida")
        return avanzar(*a)

    dj.avanzar = falla_una
    vivo.empezar("a")
    assert esperar(lambda: vivo.pasos, 30) and len(veces) == 2
    assert vivo.e.a.id == "b"
    cerrar(vivo)


@pytest.mark.parametrize("hay_antes", [True, False])
def test_siguiente_adelanta_un_pedido_ya_preparado(hay_antes):
    """Con el pedido listo para el segundo 150: sale antes si se puede, sigue siendo ese pedido, y si no, se queda como estaba."""
    dj, paso = sin_motor()
    sucesos, topes = [], []
    vivo = Vivo(dj, SalidaSimulada(4), lambda *_: None, lambda tipo, **x: sucesos.append(x.get("codigo")))
    dj.paso_normal = lambda e, normal, tope: None

    def paso_pedido(e, fichas, desde, tope):
        topes.append(tope)
        assert [f["id"] for f in fichas] == ["b"]
        if len(topes) == 1:
            return paso(150)
        dj.hacia = ["no debe quedar"]
        return paso(desde) if hay_antes else None

    dj.paso_pedido = paso_pedido
    vivo.empezar("a")
    try:
        vivo.pedir("b")
        assert esperar(lambda: vivo.linea.plan, 10)
        listo = vivo.linea.plan
        vivo.siguiente()
        assert esperar(lambda: len(topes) == 2 and not vivo.saltar, 10)
        assert topes[1] < 150 + CFG["motor"]["antes_beats"] * 0.5   # no busca más allá de la que ya estaba lista
        if hay_antes:
            assert vivo.linea.plan is not listo and vivo.linea.plan.paso.origen < 60 * FS
            assert vivo.linea.plan.atendido is listo.atendido and vivo.linea.plan.fichas is not None
        else:
            assert vivo.linea.plan is listo and "sin_salto" in sucesos and dj.hacia == []
    finally:
        cerrar(vivo)
