"""El motor como servicio: protocolo, votos, pedidos, pausa y volumen sin clics, y procesos que no quedan huérfanos."""

import copy
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psutil
import pytest
from conftest import FS
from test_motor import CFG
from test_vivo import BibliotecaViva, esperar

from dj_auto import ajustes, canal, config
from dj_auto.ficha import Biblioteca, artista_titulo, genero
from dj_auto.motor import servicio as sv
from dj_auto.motor.dj import DJ
from dj_auto.motor.salida import Aparte, Muda, Salida
from dj_auto.proceso import reunir

# La salida: volumen, pausa y apagado


def seno(segundos, hz=220):
    t = np.arange(int(segundos * FS))
    return np.repeat((0.6 * np.sin(2 * np.pi * hz * t / FS)).astype(np.float32)[:, None], 2, 1)


def llena(x):
    s = Salida({"latencia_s": 1e6})
    s.escribir(x)
    return s


def curva(y):
    """Un clic es un quiebre brusco: se ve en la segunda diferencia de la onda."""
    return np.abs(np.diff(y[:, 0], 2)).max()


def test_volumen_y_pausa_sin_clics_ni_musica_perdida():
    x = seno(12)
    s, partes, quedan = llena(x), [], []
    ordenes = {40: lambda: s.volumen(0.3), 80: lambda: s.volumen(1.0), 90: lambda: s.volumen(0.0), 130: lambda: s.volumen(0.8),
               170: lambda: s.pausar(True), 171: lambda: s.pausar(False), 200: lambda: s.pausar(True), 260: lambda: s.pausar(False)}
    for k in range(400):
        ordenes.get(k, lambda: None)()
        partes.append(s.sacar(1024))
        quedan.append(s.hay)
    y = np.concatenate(partes)
    normal = curva(x)
    assert curva(y) < 1.5 * normal                                  # ningún quiebre mayor que los de la propia onda
    brusco = np.concatenate([x[:FS], np.zeros((FS, 2), np.float32)])
    brusco[FS // 2 + 77:] = 0
    assert curva(brusco) > 5 * normal                               # la medida sí ve un corte en seco
    pausa = np.concatenate(partes[205:260])
    assert np.abs(pausa).max() == 0 and s.cortes == 0
    # Al seguir, la canción continúa donde quedó: lo que sonó en total es lo que se gastó de la reserva
    gastado = len(x) - s.hay
    assert quedan[205] == quedan[259] > quedan[260]
    corr = np.corrcoef(y[-4096:, 0], x[gastado - 4096: gastado, 0])[0, 1]
    assert corr > 0.9999


def test_apagar_baja_suave_y_tira_la_reserva():
    s = llena(seno(20))
    s.apagar(2)
    y = np.concatenate([s.sacar(1024) for _ in range(120)])
    assert curva(y) < 1.5 * curva(seno(1)) and np.abs(y[2 * FS + 2048:]).max() == 0 and np.abs(y[FS]).max() > 0
    assert s.hay == 0
    s.escribir(seno(1))   # quien toca no se queda esperando
    assert s.hay == 0


def test_sin_datos_no_revienta_y_lo_cuenta():
    s = Salida({"latencia_s": 1})
    assert np.abs(s.sacar(512)).max() == 0 and s.cortes == 0     # todavía no empezó
    s.escribir(seno(0.01))
    s.sacar(1024)
    assert s.cortes == 1


def congelar(segundos):
    """Detiene todos los hilos de este proceso, como hacen algunos cálculos escritos en C."""
    import ctypes

    ctypes.PyDLL("kernel32").Sleep(int(1000 * segundos))


def tocar(s, segundos, x=seno(0.05)):
    fin = threading.Event()
    h = threading.Thread(target=lambda: [s.escribir(x) for _ in iter(fin.is_set, True)], daemon=True)
    h.start()
    time.sleep(segundos)
    return lambda: (fin.set(), h.join(5))


@pytest.mark.skipif(sys.platform != "win32", reason="usa kernel32")
def test_el_sonido_sigue_aunque_el_motor_se_congele():
    ajustes_ = {"latencia_s": 3.0, "respuesta_s": 0.4}
    junto, aparte = Muda(ajustes_), Aparte(ajustes_, 0.8, muda=True)
    paran = [tocar(junto, 0), tocar(aparte, 1.5)]
    assert 2.5 < aparte.atraso() < 3.3
    congelar(1.5)
    time.sleep(0.5)
    assert junto.cortes >= 1 and junto.peor_s > 1        # en el mismo proceso, la música se corta
    assert aparte.cortes == 0 and aparte.peor_s < 0.4    # en el suyo, no
    aparte.pausar(True)
    time.sleep(0.4)
    antes = aparte.gastado
    time.sleep(0.4)
    assert aparte.gastado == antes
    aparte.pausar(False)
    assert esperar(lambda: aparte.gastado > antes, 2)
    aparte.volumen(0.3)
    aparte.cambiar("Otro aparato")
    assert aparte.ajustes["salida"] == "Otro aparato"
    t = time.perf_counter()
    aparte.apagar(0.5)                                    # no espera a que se vacíe la reserva
    aparte.cerrar()
    assert time.perf_counter() - t < 2 and aparte.p.poll() == 0 and aparte.cortes == 0
    for parar in paran:
        parar()
    junto.apagar(0)
    junto.cerrar()


def test_si_el_proceso_del_sonido_muere_se_sabe():
    s = Aparte({"latencia_s": 0.5}, muda=True)
    s.p.kill()
    with pytest.raises(RuntimeError, match="sonido terminó"):
        for _ in range(100):
            s.escribir(seno(0.1))
    s.cerrar()


def test_el_final_suena_completo():
    s = Aparte({"latencia_s": 1.0}, muda=True)
    t, x = time.perf_counter(), seno(0.1)
    for _ in range(20):
        s.escribir(x)
    s.cerrar()
    assert s.gastado == 20 * len(x) and s.cortes == 0 and 1.9 < time.perf_counter() - t < 4


# El servicio, con canciones simples y un motor que decide al instante


def cancion(n, bpm=120.0, g="x"):
    azar = np.random.default_rng(ord(n))
    huella = {"tiempos": np.arange(1, 390) * 0.5, "unos": np.arange(389) % 4 == 0, "bpm": bpm, "duracion": 200.0, "lufs": -14.0,
              "frag": np.arange(0, 380, 8), "f_densidad": np.ones(48)}
    return SimpleNamespace(id=n, nombre=f"01 - Grupo {n.upper()} - Tema {n}", genero=g, huella=huella,
                           capas=azar.uniform(-0.1, 0.1, (4, 200 * FS, 2)).astype(np.float32))


@pytest.fixture(scope="module")
def canciones():
    return [cancion("a"), cancion("b"), cancion("c", g="y"), cancion("d", 175.0, "z")]


@pytest.fixture
def servicio(canciones, tmp_path, monkeypatch):
    cfg = copy.deepcopy(CFG)
    cfg["rutas"]["evaluacion"] = str(tmp_path / "evaluacion")
    cfg["app"] |= {"estado_ms": 30, "cierre_suave_s": 0.2}
    sucesos = []
    monkeypatch.setattr(sv, "lista", lambda cfg: [
        {"id": c.id, "nombre": c.nombre, "artista": "", "titulo": c.nombre, "genero": c.genero, "duracion": 200.0, "lista": c.id != "a"} for c in canciones])

    def crear_dj():
        dj = DJ.__new__(DJ)
        dj.cfg, dj.avisar, dj.historial, dj.tocadas = cfg, lambda *_: None, [], []
        dj.bib, dj.azar = BibliotecaViva(canciones), np.random.default_rng(1)
        medidas = {"inicio": FS, "entrada": 3 * FS, "fin": 5 * FS, "separacion_ms": 3.0, "salto_db": 0.0, "voces_juntas_beats": 0.0}
        cand = lambda: SimpleNamespace(tecnica=SimpleNamespace(nombre="eco y salida", descripcion=""), largo=16, i=0, j=0, puntaje=1.0,
                                       factores={}, motivo="", tipo="hit", medidas=dict(medidas))

        def paso(e, fichas, segundo):
            f = next(f for f in fichas if f["id"] != e.a.id)
            return SimpleNamespace(b=dj.bib.cargar(f), candidata=cand(), origen=int(segundo * FS), union=6 * FS, sigue=10 * FS,
                                   audio=np.full((7 * FS, 2), 0.05, np.float32))

        dj.paso_normal = lambda e, normal, tope: paso(e, e.fichas, 150)
        dj.paso_pedido = lambda e, fichas, desde, tope: None if fichas[0]["g"] == "z" else paso(e, fichas, desde)
        dj.ruta = lambda e, cuantas: [{"id": c.id, "nombre": c.nombre, "genero": c.genero} for c in canciones][:cuantas]
        return dj

    s = sv.Servicio(cfg, lambda ev, **d: sucesos.append({"evento": ev} | d), crear_dj,
                    lambda a, v: Muda(a | {"latencia_s": 0.5, "respuesta_s": 5}, v, velocidad=15))
    s.fase, s.sucesos = "listo", sucesos
    s.orden = lambda orden, **d: s.atender(json.dumps({"orden": orden} | d))
    s.busca = lambda **d: [x for x in list(sucesos) if d.items() <= x.items()]
    s.ultimo = lambda: next((x for x in reversed(list(sucesos)) if x["evento"] == "estado"), {})
    yield s
    s.al_cerrar()
    if s.vivo:
        assert not s.vivo.toca.is_alive()


def empezar(s, inicio="x"):
    s.orden("empezar", inicio=inicio)
    assert esperar(lambda: s.ultimo().get("cancion"), 20), s.sucesos[-3:]


def test_ordenes_malas_se_avisan_y_no_detienen(servicio):
    for mala in ('no es json', '{"orden": "bailar"}', '{"orden": "votar"}', '[1, 2]', '{"orden": "ritmo", "nombre": "loco"}'):
        servicio.atender(mala)
    assert len(servicio.busca(evento="error", codigo="orden")) == 5
    servicio.orden("pedir", texto="Cumbia")
    assert servicio.busca(evento="advertencia", codigo="nada_suena")
    servicio.orden("estado")
    assert servicio.ultimo()["fase"] == "listo"


def test_estado_pedidos_y_advertencias(servicio):
    empezar(servicio)
    e = servicio.ultimo()
    assert e["fase"] == "sonando" and e["duracion"] == 200 and e["cancion"]["genero"] == "x"
    assert esperar(lambda: servicio.ultimo()["proxima"], 10)
    p = servicio.ultimo()["proxima"]
    assert p["tecnica"] == "eco y salida" and 0 < p["faltan"] < 200 and not p["pedido"]
    assert esperar(lambda: servicio.ultimo()["ruta"], 5)
    assert {x["id"] for x in servicio.ultimo()["ruta"]}.isdisjoint({servicio.ultimo()["cancion"]["id"], servicio.ultimo()["proxima"]["id"]})

    servicio.orden("pedir", texto="no existe")
    assert servicio.busca(evento="advertencia", codigo="no_existe", pedido="no existe")
    servicio.orden("pedir", texto="grupo")   # varias coinciden
    assert servicio.busca(evento="advertencia", codigo="varias")[0]["cuantas"] == 4
    servicio.orden("pedir", id="a")          # todavía sin separar
    assert servicio.busca(evento="advertencia", codigo="sin_preparar")

    servicio.orden("pedir", texto="Z")       # existe, pero no hay mezcla válida
    assert servicio.busca(evento="aviso", codigo="pedido", pedido="z", otro_tempo=True)
    assert esperar(lambda: servicio.busca(evento="advertencia", codigo="no_mezcla"), 10)
    a = servicio.busca(evento="advertencia", codigo="no_mezcla")[0]
    assert a["pedido"] == "z" and a["cancion"].startswith("Grupo")
    assert esperar(lambda: [(x["estado"], x["intentos"]) for x in servicio.ultimo()["pedidos"]] == [("espera", 1)], 5)   # no se pierde
    servicio.orden("quitar", n=a["n"])
    assert esperar(lambda: not servicio.ultimo()["pedidos"], 10)

    servicio.orden("pedir", texto="tema C")
    assert servicio.busca(evento="aviso", codigo="pedido", pedido="Grupo C - Tema c")
    servicio.orden("pedir", id="c")
    assert esperar(lambda: (servicio.ultimo()["proxima"] or {}).get("pedido") or servicio.ultimo()["cancion"]["id"] == "c", 10)
    assert esperar(lambda: servicio.ultimo()["cancion"]["id"] == "c", 20)


def test_los_platos_siguen_a_las_dos_canciones(servicio):
    """La mezcla empieza en el segundo 1 del cambio y termina en el 5; B sigue sola desde el 6, en su segundo 10."""
    empezar(servicio)
    assert esperar(lambda: servicio.ultimo()["proxima"], 10)
    p = servicio.ultimo()["platos"]
    assert [x["papel"] for x in p] == ["suena", "sigue"] and p[0]["id"] == servicio.ultimo()["cancion"]["id"] and p[1]["velocidad"] == 0
    assert p[0]["posicion"] == pytest.approx(servicio.ultimo()["posicion"], abs=0.1) and p[0]["duracion"] == 200
    servicio.orden("siguiente")
    assert esperar(lambda: servicio.ultimo()["votar"], 20)
    mezclas = [x for x in list(servicio.sucesos) if x["evento"] == "estado" and x.get("mezcla")]
    assert mezclas
    for x in mezclas:
        sale, entra = x["platos"]
        assert (sale["papel"], entra["papel"], sale["id"], entra["id"]) == ("sale", "entra", x["mezcla"]["de"]["id"], x["mezcla"]["a"]["id"])
    for lado in (0, 1):
        va = [x["platos"][lado]["posicion"] for x in mezclas if x["platos"][0]["id"] == mezclas[0]["platos"][0]["id"]]
        assert (np.diff(va) >= 0).all() and va[-1] > va[0]
    e = servicio.ultimo()
    assert e["platos"][0]["papel"] == "suena" and e["platos"][0]["id"] == e["cancion"]["id"]


def test_la_onda_de_algo_que_no_esta_en_la_lista(servicio):
    for id in ("../fuera", "nadie"):
        servicio.orden("onda", id=id)
        assert esperar(lambda: servicio.busca(evento="onda", id=id, n=0), 5)
    servicio.orden("estado")
    assert servicio.ultimo()["fase"] == "listo"


def test_opciones_para_un_pedido_que_no_combina(servicio):
    empezar(servicio)
    dj, llamadas = servicio.vivo.dj, []
    normal = dj.paso_pedido

    def paso_pedido(e, fichas, desde, tope, **como):
        llamadas.append((fichas[0]["id"], como))
        return normal(e, [{"id": "d", "g": "x"}], desde, tope) if como.get("igual") else normal(e, fichas, desde, tope)

    dj.paso_pedido = paso_pedido
    dj.recomendar = lambda e, fichas, desde, tope: {"id": "c", "ruta": "y/01 - Grupo C - Tema c.mp3"}
    servicio.orden("pedir", texto="Z")
    assert esperar(lambda: servicio.busca(evento="advertencia", codigo="no_mezcla"), 10)
    a = servicio.busca(evento="advertencia", codigo="no_mezcla")[0]
    assert (a["recomendada"], a["recomendada_id"], a["igual"]) == ("Grupo C - Tema c", "c", False)
    # La recomendada va delante y el pedido no se pierde
    servicio.orden("antes", n=a["n"], id="c")
    assert esperar(lambda: [x["nombre"] for x in servicio.ultimo()["pedidos"]][:2] == ["Grupo C - Tema c", "z"], 5)
    assert esperar(lambda: servicio.ultimo()["cancion"]["id"] == "c", 20)
    # Con la canción nueva tampoco combina: la quieren igual
    assert esperar(lambda: len(servicio.busca(evento="advertencia", codigo="no_mezcla")) == 2, 20)
    servicio.orden("igual", n=a["n"])
    assert esperar(lambda: llamadas[-1] == ("d", {"igual": True, "probado": True}), 10)
    assert esperar(lambda: servicio.ultimo()["cancion"]["id"] == "d", 20) and not servicio.ultimo()["pedidos"]


def test_se_avisa_antes_si_los_generos_casi_nunca_gustan_juntos(servicio, monkeypatch):
    empezar(servicio)
    monkeypatch.setattr("dj_auto.motor.vivo.estilos.choca", lambda cfg, a, b: (0, 7) if {a, b} == {"x", "Y"} else None)
    fichas = servicio.vivo.dj.bib.fichas
    next(f for f in fichas if f["id"] == "c").update(ruta="Y/c.mp3")
    servicio.orden("pedir", texto="Y")
    assert esperar(lambda: servicio.busca(evento="advertencia", codigo="no_combina"), 10)
    a = servicio.busca(evento="advertencia", codigo="no_combina")
    assert len(a) == 1 and (a[0]["sale"], a[0]["entra"], a[0]["buenas"], a[0]["total"]) == ("x", "Y", 0, 7)
    assert esperar(lambda: servicio.ultimo()["cancion"]["id"] == "c", 20)     # lo pidieron: se pone igual


def test_se_avisa_si_la_cancion_pedida_va_a_otra_velocidad(servicio):
    """Pedir una sola canción con más de 16 % de diferencia deja pocas formas de mezclarla: se dice antes y se ofrece una puente."""
    from dj_auto.app.ventana import textos

    empezar(servicio)
    ficha = next(f for f in servicio.vivo.dj.bib.fichas if f["id"] == "c")
    bpm = ficha["bpm"]
    ficha["bpm"] = 150.0       # la que suena va a 120
    servicio.vivo.dj.recomendar = lambda e, fichas, desde, tope: {"id": "d", "ruta": "y/02 - Grupo D - Tema d.mp3"}
    try:
        servicio.orden("pedir", id="c")
        assert esperar(lambda: servicio.busca(evento="advertencia", codigo="tempo_lejos"), 10)
        a = servicio.busca(evento="advertencia", codigo="tempo_lejos")
        assert len(a) == 1 and (a[0]["de"], a[0]["a"]) == (120, 150) and a[0]["recomendada_id"] == "d"
        assert [x[1] for x in textos.opciones(a[0])] == ["antes", "igual", "quitar"] and "150 BPM" in textos.FRASES["advertencia", "tempo_lejos"](a[0])
        assert esperar(lambda: servicio.ultimo()["cancion"]["id"] == "c", 20)     # la pidieron: se pone igual
    finally:
        ficha["bpm"] = bpm


def test_votar_una_transicion_con_comentario(servicio, tmp_path):
    empezar(servicio)
    servicio.orden("votar", numero=1, buena=True)
    assert servicio.busca(evento="advertencia", codigo="sin_transicion")
    servicio.orden("siguiente")
    vistos = []
    assert esperar(lambda: vistos.append(servicio.ultimo()) or vistos[-1]["votar"], 30)
    mezclas = [v["mezcla"]["avance"] for v in vistos if v["mezcla"]]
    assert mezclas and mezclas == sorted(mezclas) and 0 <= mezclas[0] and mezclas[-1] <= 1   # se ve avanzar antes de pedir el voto
    v = servicio.ultimo()["votar"]
    assert v["numero"] == 1 and v["tecnica"] == "eco y salida"
    servicio.orden("votar", numero=1, buena=False, comentario="  corta la voz ")
    assert esperar(lambda: servicio.ultimo()["votar"] is None, 5)
    assert servicio.busca(evento="voto", numero=1, buena=False)
    linea = json.loads((tmp_path / "evaluacion" / "escuchas.jsonl").read_text("utf-8").splitlines()[-1])
    assert linea["nota"] == "mala" and linea["comentario"] == "corta la voz" and linea["archivo"] == "1-eco-y-salida.wav"
    servicio.orden("aprendido")
    a = servicio.busca(evento="aprendido")[-1]
    assert a["votos"] == 1 and a["buenas"] == 0 and a["tecnicas"][0]["nombre"] == "eco y salida"


def test_mezclar_ya_no_corta_a_la_que_esta_por_entrar(servicio):
    """El cambio ya salió hacia el sonido pero todavía no se oye: se avisa y no se busca otro."""
    empezar(servicio)
    servicio.orden("siguiente")
    assert esperar(lambda: servicio.vivo.linea.sonando, 20)
    p, servicio.vivo._atraso = servicio.vivo.linea.sonando, lambda: 1e3
    servicio.orden("siguiente")
    assert servicio.busca(evento="aviso", codigo="ya_viene", pedido=sv.titulo(p.paso.b.nombre)) and servicio.vivo.entrada.empty()
    del servicio.vivo._atraso


def test_pausa_ritmo_volumen_y_parar(servicio):
    empezar(servicio)
    servicio.orden("pausa")
    assert esperar(lambda: servicio.ultimo()["pausa"], 5)
    time.sleep(0.2)
    antes = servicio.ultimo()["tocado_s"]
    time.sleep(0.4)
    assert servicio.ultimo()["tocado_s"] == antes            # a esta velocidad habrían pasado 6 s
    servicio.orden("seguir")
    assert esperar(lambda: servicio.ultimo()["tocado_s"] > antes, 5)
    servicio.orden("volumen", valor=0.5)
    assert servicio.vivo.salida.meta == 0.25
    servicio.orden("ritmo", nombre="rapido")
    assert esperar(lambda: servicio.ultimo()["ritmo"] == "rapido", 5)
    servicio.orden("parar")
    assert esperar(lambda: servicio.ultimo()["fase"] == "listo", 15)
    assert servicio.busca(evento="aviso", codigo="paro")
    empezar(servicio, "y")                                     # se puede volver a empezar
    assert servicio.ultimo()["fase"] == "sonando"


def test_empezar_con_algo_que_no_existe(servicio):
    servicio.orden("empezar", inicio="Vals")
    assert esperar(lambda: servicio.busca(evento="advertencia", codigo="no_empieza"), 10)
    assert servicio.fase == "listo" and servicio.vivo is None


def test_la_ventana_trabada_no_frena_al_motor():
    abierto = threading.Event()

    class Trabada:
        lineas = []

        def write(self, x):
            abierto.wait(20)
            self.lineas.append(json.loads(x))

        def flush(self):
            pass

    c = canal.Canal(Trabada())
    t = time.perf_counter()
    for k in range(5000):
        c("estado", k=k)
    c("aviso", texto="importante")
    assert time.perf_counter() - t < 1
    abierto.set()
    c.vaciar(5)
    assert esperar(lambda: any(x.get("k") == 4999 for x in Trabada.lineas), 5)
    assert len(Trabada.lineas) <= 4 and any(x["evento"] == "aviso" for x in Trabada.lineas)


# El proceso de verdad, con una biblioteca vacía


def lanzar(tmp_path, *extra):
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "dj_auto.motor.servicio", "--muda", *extra], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, encoding="utf-8", env=os.environ | {"DJ_AUTO_DATOS": str(tmp_path)})
    lineas = []
    threading.Thread(target=lambda: lineas.extend(p.stdout), daemon=True).start()
    return p, lineas


def test_proceso_habla_solo_json_y_cierra_al_cerrar_la_entrada(tmp_path):
    p, lineas = lanzar(tmp_path)
    try:
        assert esperar(lambda: any('"listo"' in x and '"evento": "listo"' in x for x in lineas), 120)
        p.stdin.write('{"orden": "empezar", "inicio": "Cumbia"}\nbasura\n')
        p.stdin.flush()
        assert esperar(lambda: any("no_empieza" in x for x in lineas) and any('"codigo": "orden"' in x for x in lineas), 60)
        p.stdin.close()
        assert p.wait(20) == 0
    finally:
        p.kill()
    sucesos = [json.loads(x) for x in lineas]   # cada línea es JSON, aunque el motor imprima avisos
    assert [x["canciones"] for x in sucesos if x["evento"] == "biblioteca"] == [[]] and sucesos[-1]["evento"] == "adios"
    assert "listo en" in (tmp_path / "registros" / "motor.log").read_text("utf-8")


def test_si_muere_la_ventana_el_motor_termina(tmp_path):
    """El padre muere de golpe y otro proceso conserva su tubería: el motor debe notarlo igual.

    Se usa el Python base: el lanzador de `.venv` ya cierra a sus hijos y taparía un fallo.
    """
    codigo = (
        "import os, subprocess, sys, time\n"
        "p = subprocess.Popen([sys.executable, '-X', 'utf8', '-m', 'dj_auto.motor.servicio', '--muda', '--padre', str(os.getpid())], stdin=sys.stdin, stdout=subprocess.DEVNULL)\n"
        "print(p.pid, flush=True)\n"
        "time.sleep(300)\n")
    rutas = os.pathsep.join([str(config.RAIZ / "src"), *(x for x in sys.path if x.endswith("site-packages"))])
    padre = subprocess.Popen([sys._base_executable, "-c", codigo], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                             env=os.environ | {"DJ_AUTO_DATOS": str(tmp_path), "PYTHONPATH": rutas})
    pid = int(padre.stdout.readline())
    motor = psutil.Process(pid)
    registro = tmp_path / "registros" / "motor.log"
    assert esperar(lambda: registro.exists() and "motor" in registro.read_text("utf-8"), 60)
    familia = [motor, *motor.children(recursive=True)]
    assert padre.pid != pid
    padre.kill()   # la prueba conserva abierta la tubería: solo queda mirar si el padre existe
    _, vivos = psutil.wait_procs(familia, 30)
    for x in vivos:
        x.kill()
    padre.stdin.close()
    assert not vivos and "la ventana ya no existe" in registro.read_text("utf-8")


# Música fuera de la carpeta del programa


def test_musica_de_otras_carpetas_sin_copiarla(tmp_path, cfg, monkeypatch):
    monkeypatch.setenv("DJ_AUTO_DATOS", str(tmp_path / "datos"))
    usb = tmp_path / "usb"
    for r in ("Salsa/uno.mp3", "Mix/Cumbia/dos.mp3", "Mix/tres.mp3", "notas.txt"):
        (usb / r).parent.mkdir(parents=True, exist_ok=True)
        (usb / r).write_bytes(r.encode())
    (Path(cfg["rutas"]["musica"]) / "Rock").mkdir()
    (Path(cfg["rutas"]["musica"]) / "Rock" / "cero.mp3").write_bytes(b"0")
    assert ajustes.leer()["fuentes"] == []
    ajustes.agregar_fuentes([usb / "Salsa"])
    ajustes.agregar_fuentes([usb / "Mix"])
    ajustes.agregar_fuentes([usb / "Mix" / "tres.mp3"], "Merengue")
    r = {a.name: (ruta, g) for a, ruta, g in reunir(cfg, ajustes.leer()["fuentes"])}
    assert r["cero.mp3"] == ("Rock/cero.mp3", None) and r["uno.mp3"][1] == "Salsa" and r["dos.mp3"][1] == "Cumbia" and r["tres.mp3"][1] == "Merengue"
    assert Path(r["uno.mp3"][0]) == (usb / "Salsa" / "uno.mp3").resolve() and len(r) == 4
    assert genero({"ruta": r["uno.mp3"][0], "genero": None}) == "Salsa" and genero({"ruta": "x.mp3"}) == ""
    # Un archivo de ajustes roto no impide abrir
    ajustes.archivo().write_text("{", "utf-8")
    assert ajustes.leer() == ajustes.INICIAL


def test_una_biblioteca_vieja_recibe_la_columna_de_genero(tmp_path):
    import sqlite3
    from contextlib import closing

    from dj_auto import ficha

    with closing(sqlite3.connect(tmp_path / "biblioteca.sqlite")) as c, c:
        c.executescript(ficha.ESQUEMA)
        c.execute("INSERT INTO canciones (id, ruta, duracion, modelo, bpm, confianza_beat, confianza_uno, tiempos, unos, mapa_tempo, segundos_analisis)"
                  " VALUES ('1', 'Salsa/x.mp3', 9, 'm', 100, 1, 1, '[]', '[]', '[]', 1)")
    b = Biblioteca(tmp_path)
    assert genero(b.lista()[0]) == genero(b.todas()[0]) == "Salsa"
    b.actualizar_ruta("1", "D:/x/y.mp3", "Bolero")
    b.actualizar_ruta("1", "D:/x/z.mp3")
    assert genero(b.leer("1")) == "Bolero" and b.leer("1")["ruta"] == "D:/x/z.mp3"


@pytest.mark.parametrize("nombre, esperado", [
    ("01 - Avicii - Wake Me Up", ("Avicii", "Wake Me Up")), ("Don Omar - Dile (Official Video)", ("Don Omar", "Dile")),
    ("07. 17 Años", ("", "17 Años")), ("Obsesión", ("", "Obsesión")), ("24 Horas - Tema [Lyrics HD]", ("24 Horas", "Tema"))])
def test_nombre_para_leer(nombre, esperado):
    assert artista_titulo(nombre) == esperado
