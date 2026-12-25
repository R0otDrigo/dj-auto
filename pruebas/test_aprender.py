"""El programa aprende solo de los votos: con gustos inventados se comprueba que los descubre y que no se engaña."""

import json

import numpy as np

from dj_auto import diario
from dj_auto.motor import aprender, gusto
from dj_auto.tecnicas.inventada import COLA, Buscador


def mezcla(azar, tecnica="loop que se acorta", receta=None):
    return {"tecnica": tecnica, "beats": 16, "factores": {k: float(azar.random()) for k in aprender.FACTORES},
            "medidas": {"separacion_ms": float(azar.uniform(0, 20)), "salto_db": float(azar.normal(0, 1)), "voces_juntas_beats": 0.0,
                        "receta": receta or {}}}


def votar(tmp_path, gusta, cuantas, semilla=0):
    """Escribe sesiones de 5 mezclas con su reporte y su voto, como hace la página."""
    azar = np.random.default_rng(semilla)
    cfg = {"rutas": {"evaluacion": str(tmp_path / "ev"), "salidas": str(tmp_path / "sal")}}
    (tmp_path / "ev").mkdir(parents=True)
    lineas = []
    for s in range(cuantas // 5):
        ms = [mezcla(azar) | {"archivo": f"{n}-loop-que-se-acorta.wav"} for n in range(5)]
        d = tmp_path / "sal" / "mezclas" / f"s{s}"
        d.mkdir(parents=True)
        (d / "reporte.json").write_text(json.dumps({"mezclas": ms}), "utf-8")
        lineas += [json.dumps({"sesion": f"s{s}", "archivo": m["archivo"], "nota": "buena" if gusta(m, azar) else "mala"}) for m in ms]
    (tmp_path / "ev" / "escuchas.jsonl").write_text("\n".join(lineas) + "\n", "utf-8")
    return cfg


def test_descubre_un_gusto_y_lo_usa(tmp_path):
    cfg = votar(tmp_path, lambda m, z: m["factores"]["hit"] + 0.15 * z.normal() > 0.5, 100)
    w, examen = aprender.modelo(cfg)
    assert examen["acierto_modelo"] > examen["acierto_promedio"] + 0.15 and examen["confianza"] > 0.9
    z = np.random.default_rng(9)
    p = lambda hit: aprender._predecir(w, aprender._rasgos([aprender.ejemplo((m := mezcla(z)) | {"factores": m["factores"] | {"hit": hit}})]))[0]
    assert np.mean([p(0.95) for _ in range(20)]) > np.mean([p(0.05) for _ in range(20)]) + 0.4


def test_con_votos_al_azar_casi_no_influye(tmp_path):
    confianzas = [aprender.modelo(votar(tmp_path / str(k), lambda m, z: z.random() < 0.5, 90, k))[1]["confianza"] for k in range(12)]
    assert np.median(confianzas) < 0.2


def test_aprende_al_momento_y_no_olvida_al_borrar_audios(tmp_path):
    cfg = votar(tmp_path, lambda m, z: m["factores"]["hit"] > 0.5, 60)
    antes = aprender.modelo(cfg)[0]
    archivo = tmp_path / "ev" / "escuchas.jsonl"
    # Cambia de opinión en la última: vale el voto nuevo y el modelo se rehace
    ultimo = json.loads(archivo.read_text("utf-8").splitlines()[-1])
    otro = ultimo | {"nota": "mala" if ultimo["nota"] == "buena" else "buena"}
    with archivo.open("a", encoding="utf-8") as f:
        f.write(json.dumps(otro) + "\n")
    datos = aprender.recordar(cfg)
    assert len(datos) == 60 and datos[-1]["buena"] == (otro["nota"] == "buena")
    assert np.abs(aprender.modelo(cfg)[0] - antes).max() > 1e-3
    import shutil

    shutil.rmtree(tmp_path / "sal")
    aprender._cache.clear()
    assert len(aprender.recordar(cfg)) == 60


def test_las_recetas_nuevas_heredan_de_las_buenas():
    z = np.random.default_rng(0)
    n = 4 + COLA
    pa, pb = z.uniform(0.5, 1, (n, 4)), z.uniform(0.5, 1, (n, 4))
    buena = {"capas": [[3, 3, 0, 0, 0, 0], [3, 2, 1, 0, 0, 0], [0, 0, 3, 3, 3, 3], [0, 1, 2, 3, 3, 3]], "bajo": 2, "filtro": "sube", "pesos": [1.0] * 9}
    mala = {"capas": [[3, 3, 3, 3, 0, 0], [0] * 6, [3, 3, 3, 3, 3, 3], [0, 0, 0, 0, 3, 3]], "bajo": 4, "filtro": "baja"}
    lejos = lambda v, r: np.abs(v[:, :4] - np.array(r["capas"])[:, :4]).mean()
    con, sin, copias = [], [], 0
    for k in range(12):
        v, *_ = Buscador(pa, pb, 2.0, 2.0, 0.8, 0.8, np.random.default_rng(k), [buena], [mala]).buscar()
        u, *_ = Buscador(pa, pb, 2.0, 2.0, 0.8, 0.8, np.random.default_rng(k)).buscar()
        con.append(lejos(v, buena) - lejos(v, mala))
        sin.append(lejos(u, buena) - lejos(u, mala))
        copias += lejos(v, buena) == 0
    assert np.mean(con) < np.mean(sin) - 0.1   # más cerca de lo que gustó y más lejos de lo que no
    assert copias < 6                          # hereda, no copia
    base = np.ones(9)
    hijos = [aprender.heredar_pesos([buena | {"pesos": [2.0] * 9}] * 6, base, np.random.default_rng(k)).mean() for k in range(60)]
    assert np.mean(np.array(hijos) > 1.6) > 0.5 and min(hijos) < 1.4   # casi siempre hereda; a veces explora
    veces = [aprender.sortear(("ninguno", "sube", "baja"), "filtro", (0.4, 0.35, 0.25), [buena] * 8, [mala] * 8, np.random.default_rng(k)) for k in range(200)]
    assert veces.count("sube") > 90 and veces.count("baja") > 3


def test_votar_en_vivo_ensena_de_inmediato(tmp_path):
    from types import SimpleNamespace

    from dj_auto.motor.vivo import FS, Vivo, atender

    cfg = {"rutas": {"evaluacion": str(tmp_path / "ev")}}
    receta = {"capas": [[3, 0, 0]] * 4, "bajo": 1, "filtro": "sube", "remate": "ninguno", "pesos": [1.0] * 9}
    z = np.random.default_rng(0)
    pasos = [mezcla(z, "inventada", receta) | {"a": "x", "b": "y", "en_sesion": [10 * k, 10 * k + 5, 10 * k + 8]} for k in (1, 2, 9)]
    vivo, avisos = Vivo.__new__(Vivo), []
    vivo.dj, vivo.pasos, vivo.sesion, vivo.preguntada, vivo.avisar = SimpleNamespace(cfg=cfg), pasos, "vivo-1", 0, avisos.append
    vivo.ajustes, vivo.linea, vivo.salir = {"latencia_s": 2.0}, SimpleNamespace(entregado=5 * FS), lambda: None
    assert not vivo.calificar(True) and not aprender.recordar(cfg)
    vivo.linea.entregado = 40 * FS   # sonaron dos; la tercera es futura
    vivo._pedir_voto()
    vivo._pedir_voto()
    assert sum("¿Qué tal" in a for a in avisos) == 1
    atender(vivo, ["buena\n"])
    r = aprender.recordar(cfg)
    assert len(r) == 1 and r[0]["buena"] and aprender.familia(cfg)[0] == [receta]
    atender(vivo, ["Mala\n"])   # cambió de opinión
    assert len(aprender.recordar(cfg)) == 1 and aprender.familia(cfg) == ([], [receta])


def test_el_costo_no_crece_con_los_votos():
    z = np.random.default_rng(0)
    datos = []
    for i in range(aprender.RECIENTES):
        x = aprender.ejemplo(mezcla(z))
        datos.append(x | {"sesion": f"s{i // 5}", "buena": x["factores"]["hit"] > 0.5})
    vistos, original = [], aprender._ajustar
    aprender._ajustar = lambda X, y, f: vistos.append(len(X)) or original(X, y, f)
    try:
        examen = aprender._examinar(datos, 4.0)
    finally:
        aprender._ajustar = original
    assert len(vistos) <= aprender.EXAMENES and max(vistos) < aprender.RECIENTES
    assert examen["acierto_modelo"] > 0.9 > examen["acierto_promedio"]


def test_las_parejas_reservadas_no_ensenan(tmp_path):
    """Sus votos quedan guardados para la prueba a ciegas, pero el modelo nunca los ve."""
    ev = tmp_path / "evaluacion"
    ev.mkdir()
    (ev / "parejas_prueba.json").write_text(json.dumps({"parejas": [{"nombre_a": "Uno", "nombre_b": "Dos"}]}), "utf-8")
    cfg = {"rutas": {"evaluacion": str(ev)}, "motor": {}}
    paso = lambda a, b: {"a": a, "b": b, "tecnica": "corte en el uno", "beats": 16, "factores": {},
                         "medidas": {"separacion_ms": 5, "salto_db": 0, "voces_juntas_beats": 0}}
    aprender.votar_en_vivo(cfg, "fiesta", 1, paso("Uno", "Dos"), True)
    aprender.votar_en_vivo(cfg, "fiesta", 2, paso("Dos", "Uno"), False)   # al revés también está reservada
    aprender.votar_en_vivo(cfg, "fiesta", 3, paso("Uno", "Tres"), True)
    assert len((ev / "escuchas.jsonl").read_text("utf-8").splitlines()) == 3
    assert len(aprender.recordar(cfg)) == 1
    assert gusto.votos(cfg) == {"corte en el uno": [True]}   # tampoco cuentan en el promedio por técnica


def test_la_prueba_reservada_del_proyecto_esta_completa():
    from dj_auto.config import RAIZ

    r = json.loads((RAIZ / "evaluacion" / "parejas_prueba.json").read_text("utf-8"))["parejas"]
    assert [x["tipo"] for x in r].count("facil") == 10 == [x["tipo"] for x in r].count("dificil")
    assert len({frozenset((x["a"], x["b"])) for x in r}) == 20


def test_quien_empieza_de_cero_parte_de_lo_entrenado(tmp_path):
    cfg = {"rutas": {"evaluacion": str(tmp_path / "ev"), "salidas": str(tmp_path / "sal")}, "motor": {}}
    n = aprender.empezar_con_base(cfg)
    assert n >= 100 and n == len(aprender.recordar(cfg)) == aprender.de_base(cfg)
    assert aprender.empezar_con_base(cfg) == 0                      # solo la primera vez
    paso = {"tecnica": "inventada", "beats": 32, "a": "Una", "b": "Otra", "ids": ["1", "2"], "generos": ["Salsa", "Salsa"], "factores": {},
            "medidas": {"separacion_ms": 5.0, "salto_db": 0.0, "voces_juntas_beats": 0.0}}
    aprender.votar_en_vivo(cfg, "mia", 1, paso, True, "me gustó")
    assert len(aprender.recordar(cfg)) == n + 1 and aprender.de_base(cfg) == n      # los propios se suman
    assert f"{n + 1} votos recordados ({n} venían con el programa)" in aprender.resumen(cfg)


def test_la_base_no_pisa_votos_ni_se_impone(tmp_path):
    cfg = votar(tmp_path, lambda m, z: True, 5)
    antes = (tmp_path / "ev" / "escuchas.jsonl").read_bytes()
    assert aprender.empezar_con_base(cfg | {"motor": {}}) == 0 and (tmp_path / "ev" / "escuchas.jsonl").read_bytes() == antes
    sin = {"rutas": {"evaluacion": str(tmp_path / "otra")}, "motor": {"votos_de_base": False}}
    assert aprender.empezar_con_base(sin) == 0 and not (tmp_path / "otra").exists()


def test_la_base_no_lleva_canciones_ni_comentarios():
    x = diario.leer(aprender.BASE)
    assert {k for y in x for k in y} == {"sesion", "archivo", "nota", "mezcla"} and all(y["sesion"].startswith("base-") for y in x)
    assert not {"a", "b", "ids", "comentario"} & {k for y in x for k in y["mezcla"]}
