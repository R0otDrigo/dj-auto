"""Aprender de mezclas de DJs: mezclas armadas aquí mismo, donde se sabe qué suena y cuándo cambia cada instrumento."""

import copy
import json

import numpy as np
import pytest

from dj_auto import config, diario
from dj_auto.analisis import mezcla_dj as md
from dj_auto.analisis.capas import FS
from dj_auto.motor import estilos, maestros
from dj_auto.tecnicas import fusion


def cuatro_capas(semilla: int, beats: int, paso: float) -> tuple[np.ndarray, np.ndarray]:
    """Una canción falsa por capas y sus beats: batería con dibujo propio, bajo y acordes que cambian, y una voz con frases."""
    azar, n = np.random.default_rng(semilla), int((beats + 2) * paso * FS)
    t = 0.3 + np.arange(beats + 1) * paso
    x = np.zeros((4, n), np.float32)
    dibujo, escala = azar.random((2, 8)) > 0.45, azar.permutation(12)
    for b in range(beats):
        i, largo = int(t[b] * FS), int(paso * FS)
        s = np.arange(largo) / FS
        for k in range(4):                         # bombo o caja en cada cuarto de beat, según el dibujo de la canción
            q, j = np.arange(int(0.06 * FS)) / FS, i + k * largo // 4
            if dibujo[0, (b * 4 + k) % 8] or k == 0:
                x[0, j: j + len(q)] += 0.6 * np.sin(2 * np.pi * (55 + 4 * semilla) * q) * np.exp(-q * 40)
            if dibujo[1, (b * 4 + k) % 8]:
                x[0, j: j + len(q)] += 0.25 * azar.normal(size=len(q)) * np.exp(-q * (60 + 25 * semilla))
        nota = escala[(b // 4) % 4]
        aire = np.minimum(1, np.minimum(s, s[::-1]) * 60)
        x[1, i: i + largo] = 0.3 * aire * np.sin(2 * np.pi * 55 * 2 ** (nota / 12) * s)
        x[2, i: i + largo] = 0.1 * aire * sum(np.sin(2 * np.pi * 220 * 2 ** ((nota + d) / 12) * s) for d in (0, 4, 7))
        if b % 16 < 12:
            x[3, i: i + largo] = 0.2 * aire * np.sin(2 * np.pi * (330 + 40 * semilla) * 2 ** (escala[b % 7] / 12) * s)
    return np.repeat(x[:, :, None], 2, 2), t


def unir(a, b, desde_b: int, sale: dict[int, int], entra: dict[int, int], total: int):
    """A desde su principio; B desde el beat `desde_b` de la mezcla. `sale` y `entra`: compás en que cambia cada capa."""
    (xa, ta), (xb, tb) = a, b
    paso = ta[1] - ta[0]
    ta = ta[0] + np.arange(total + 1) * paso
    y = np.zeros((4, int(ta[total] * FS), 2), np.float32)
    for k in range(4):
        fin = int(ta[min(total, 4 * sale[k])] * FS)
        y[k, :fin] += xa[k, :fin]
        ini = int(ta[min(total, 4 * entra[k])] * FS)
        corre = int(round((ta[desde_b] - tb[0]) * FS))
        y[k, ini:] += xb[k, ini - corre: y.shape[1] - corre]
    return y, ta


@pytest.fixture(scope="module")
def pareja():
    return cuatro_capas(1, 160, 0.5), cuatro_capas(2, 160, 0.5)


def medir(pareja, sale, entra, total=128, desde_b=48):
    a, b = pareja
    y, tm = unir(a, b, desde_b, sale, entra, total)
    q = np.arange(total + 1)
    tb = np.where(q >= desde_b, b[1][np.clip(q - desde_b, 0, 160)], np.nan)
    return md.volumenes(y, a[0], b[0], tm, a[1][q], tb)


def test_ve_cuando_cambia_cada_instrumento(pareja):
    """A y B conviven 8 compases: entra la melodía de B, cambia la base y al final se va la melodía de A."""
    ca, cb = medir(pareja, {0: 18, 1: 18, 2: 22, 3: 15}, {0: 18, 1: 18, 2: 14, 3: 22})
    p = md.plan(ca, cb)
    assert p["inicio"] == 14 and p["compases"] == 8, p
    assert (p["base"], p["bajo"], p["sale"], p["entra"], p["calla"], p["voz"]) == (4, 4, 8, 0, 1, 8), p


def test_un_corte_no_parece_una_fusion(pareja):
    ca, cb = medir(pareja, dict.fromkeys(range(4), 16), dict.fromkeys(range(4), 16))
    assert md.plan(ca, cb)["compases"] <= 1


def test_cuenta_el_principio_de_b_puesto_en_vuelta():
    """La melodía de B se calla al principio, y el DJ pone en vuelta los compases que vienen después para que se oiga antes."""
    a, (xb, tb) = cuatro_capas(1, 160, 0.5), cuatro_capas(2, 160, 0.5)
    muda = xb.copy()
    muda[2, : int(tb[32] * FS)] = 0                          # en la canción, 8 compases sin melodía
    y, tm = unir(a, (muda, tb), 48, {0: 20, 1: 20, 2: 20, 3: 20}, {0: 20, 1: 20, 2: 20, 3: 22}, 128)
    ini, fin = int(tm[64] * FS), int(tm[80] * FS)            # la vuelta suena en los compases 16 a 19
    y[2, ini:fin] += xb[2, int(tb[32] * FS): int(tb[32] * FS) + fin - ini]
    q = np.arange(129)
    ga, gb = md.volumenes(y, a[0], muda, tm, a[1][q], np.where(q >= 48, tb[np.clip(q - 48, 0, 160)], np.nan))
    p = md.plan(ga, gb)
    assert np.isfinite(gb[2, 16:20]).all() and np.isnan(gb[2, 12:16]).all()
    assert p["inicio"] + p["entra"] == 16 and p["compases"] == 4, p


def test_si_entre_las_dos_suena_otra_cosa_no_inventa_un_plan(pareja):
    ca, cb = medir(pareja, dict.fromkeys(range(4), 14), dict.fromkeys(range(4), 19))
    assert md.plan(ca, cb) is None


# --- Reconocer ---

def test_reconoce_cada_cancion_y_deja_sin_nombre_lo_que_no_conoce():
    """Tres canciones seguidas, la del medio no está en la biblioteca. La segunda conocida entra por la mitad."""
    azar, cfg = np.random.default_rng(3), config.cargar()
    suyas = [azar.random((200, 25)).astype(np.float32) for _ in range(4)]
    ajena = azar.random((100, 25)).astype(np.float32)
    mezcla = np.concatenate([suyas[2][:120], ajena, suyas[0][60:180]]) + azar.normal(0, 0.05, (340, 25)).astype(np.float32)
    p, j = (np.stack(x) for x in zip(*(md.alinear(md.comparable(mezcla), md.comparable(x), cfg["maestros"]["ventana_beats"]) for x in suyas)))
    partes = md.tramos(p, j, cfg)
    assert [x["cancion"] for x in partes] == [2, 0]
    a, b = partes
    assert a["desde"] == 0 and abs(a["hasta"] - 120) <= 16 and abs(b["desde"] - 220) <= 16 and b["hasta"] == 340
    assert set(a["corre"]) == {0} and set(b["corre"]) == {160}        # el beat 220 de la mezcla es el 60 de esa canción


def test_una_vuelta_dentro_de_la_misma_cancion_no_es_un_cambio():
    azar, cfg = np.random.default_rng(4), config.cargar()
    x, otra = azar.random((2, 200, 25)).astype(np.float32)
    mezcla = np.concatenate([x[:80], x[48:200]])       # el DJ repite 32 beats
    p, j = (np.stack(v) for v in zip(*(md.alinear(md.comparable(mezcla), md.comparable(c), 32) for c in (x, otra))))
    partes = md.tramos(p, j, cfg)
    assert len(partes) == 1 and len(partes[0]["corre"]) == 232 and (partes[0]["corre"][0], partes[0]["corre"][-1]) == (0, 32)


# --- Usar lo aprendido ---

PLAN = {"compases": 8, "base": 4, "bajo": 4, "percusion": 2, "sale": 6, "entra": 2, "baja": 4, "sube": 4, "calla": 3, "voz": 8}


@pytest.fixture
def cfg(tmp_path):
    c = copy.deepcopy(config.cargar())
    c["rutas"] |= {"evaluacion": str(tmp_path), "salidas": str(tmp_path / "salidas")}
    return c


def anotar(cfg, cambios, id="m1"):
    diario.anotar(maestros.archivo(cfg), {"id": id, "version": maestros.VERSION, "archivo": "boda.mp3", "duracion_s": 3600, "sin_nombre_s": 300, "biblioteca": 36, "canciones": [{}] * 9,
                                          "cambios": [{"a": "x", "b": "y", "ids": ["1", "2"], "generos": ["Salsa", "Cumbia"], "suena_s": 90, "sin_voz_s": 4, "plan": PLAN} | x for x in cambios]})


def test_sin_mezclas_de_dj_no_cambia_nada(cfg):
    assert maestros.guias(cfg) == [] and maestros.gusto_largo(cfg, 32) is None and not maestros.juntan(cfg)
    assert maestros.contar(cfg) == "Todavía no leí ninguna mezcla de DJ."


def test_los_cortes_se_cuentan_pero_no_ensenan(cfg):
    anotar(cfg, [{}, {"plan": PLAN | {"compases": 0}}, {"plan": PLAN | {"compases": 1}}])
    r = maestros.resumen(cfg)
    assert (r["cambios"], r["fundidos"], r["cortes"]) == (3, 1, 2) and maestros.guias(cfg) == [PLAN]
    assert "corta de golpe" in maestros.contar(cfg)


def test_leer_otra_vez_una_mezcla_reemplaza_lo_anterior(cfg):
    anotar(cfg, [{}, {}])
    anotar(cfg, [{}])
    assert maestros.resumen(cfg)["mezclas"] == 1 and maestros.resumen(cfg)["cambios"] == 1


def test_la_prueba_a_ciegas_no_ensena(cfg, tmp_path):
    (tmp_path / "parejas_prueba.json").write_text(json.dumps({"parejas": [{"a": "1", "b": "2", "nombre_a": "x", "nombre_b": "y"}]}), "utf-8")
    anotar(cfg, [{}, {"a": "z", "ids": ["3", "2"]}])
    assert len(maestros.cambios(cfg)) == 1


def test_prefiere_los_ejemplos_de_esos_generos(cfg):
    otro = PLAN | {"compases": 16}
    anotar(cfg, [{}] * 4 + [{"generos": ["Reggaetón", "Reggaetón"], "plan": otro}] * 5)
    assert maestros.guias(cfg, False, "Cumbia", "Salsa") == [PLAN] * 4
    assert len(maestros.guias(cfg, False, "Merengue", "Salsa")) == 9          # sin ejemplos propios, sirven todos
    assert maestros.guias(cfg, True) == []                                    # ninguno deja cantar a A hasta el final


def test_el_largo_influye_solo_con_bastantes_cambios(cfg):
    anotar(cfg, [{}] * 19)
    assert maestros.gusto_largo(cfg, 32) is None
    anotar(cfg, [{}] * 20)
    assert maestros.gusto_largo(cfg, 32) == pytest.approx(1) and maestros.gusto_largo(cfg, 128) < 0.2


def test_que_los_djs_junten_dos_generos_cuenta_hasta_que_haya_votos(cfg):
    antes = estilos.gusta(cfg, "Salsa", "Cumbia")
    anotar(cfg, [{}] * 9)
    assert estilos.gusta(cfg, "Cumbia", "Salsa") > antes and estilos.gusta(cfg, "Salsa", "Merengue") == antes


def test_los_planes_nuevos_se_parecen_a_los_de_un_dj():
    """Un plan de DJ no dice nada de las vueltas: eso se sigue sorteando."""
    azar, cierres = np.random.default_rng(1), np.arange(0, 65, 2)
    con = fusion.sortear_planes(16, 600, azar, [PLAN], cierres, True)
    hijos, resto = (np.mean(fusion.parecido(fusion.vector({k: v[q] for k, v in con.items()}, 16), PLAN)) for q in (slice(0, 300), slice(300, None)))
    assert hijos > resto + 0.1 and set(con["vuelta_a"][:300]) == {0, 1}


# --- Una mezcla completa, con dobles del detector y del separador ---

class Falsa:
    def __init__(self, nombre, genero, capas, t, carpeta):
        carpeta.mkdir()
        self.id = self.nombre = nombre
        self.genero, self.capas, self.carpeta = genero, capas, carpeta
        self.huella = {"tiempos": t, "unos": np.arange(len(t)) % 4 == 0, "bpm": 60 / float(t[1] - t[0]), "compases": np.arange(0, len(t), 4),
                       "secciones": [{"desde": 0, "hasta": 20, "nombre": "verse"}, {"desde": 20, "hasta": 99, "nombre": "chorus"}]}

    def soltar(self):
        pass


def test_lee_una_mezcla_de_principio_a_fin(cfg, tmp_path, monkeypatch):
    """Dos canciones conocidas y un archivo de verdad: salen los nombres, el minuto del cambio y su plan. El audio no se guarda."""
    import soundfile as sf

    a, b = cuatro_capas(1, 160, 0.5), cuatro_capas(2, 160, 0.5)
    y, tm = unir(a, b, 72, {0: 26, 1: 26, 2: 30, 3: 23}, {0: 26, 1: 26, 2: 22, 3: 30}, 200)
    ruta = tmp_path / "boda ñ.wav"
    sf.write(ruta, y.sum(0), FS)
    cs = [Falsa("Una", "Salsa", *a, tmp_path / "una"), Falsa("Otra", "Cumbia", *b, tmp_path / "otra"), Falsa("Ausente", "Cumbia", *cuatro_capas(5, 160, 0.5), tmp_path / "ausente")]
    pedido, real = [0.0], maestros._trozo
    monkeypatch.setattr(maestros, "_trozo", lambda wav, desde, hasta: (pedido.__setitem__(0, max(0.0, desde)), real(wav, desde, hasta))[1])
    cfg["maestros"]["trozo_s"] = 40          # obliga a leer por partes

    class Detector:
        def analizar(self, x, fs):
            t = tm - pedido[0]
            return type("B", (), {"tiempos": t[(t >= 0) & (t < len(x) / fs - 0.1)]})

    class Separador:
        def separar(self, x):
            i = int(pedido[0] * FS)
            return y[:, i: i + len(x)]

    etapas = []
    r = maestros.leer_mezcla(cfg, ruta, cs, Detector(), Separador(), lambda e, *_: etapas.append(e))
    assert [c["nombre"] for c in r["canciones"]] == ["Una", "Otra"] and r["sin_nombre_s"] < 5 and r["faltan"] == []
    c, = r["cambios"]
    assert (c["a"], c["b"], c["generos"], c["sale"], c["entra"]) == ("Una", "Otra", ["Salsa", "Cumbia"], "chorus", "verse")
    assert c["minuto"] == pytest.approx(tm[88] / 60, abs=0.02) and c["dura_s"] == pytest.approx(16, abs=0.1) and c["sin_voz_s"] == pytest.approx(14, abs=2.1)
    assert {k: c["plan"][k] for k in ("compases", "base", "bajo", "sale", "entra", "calla", "voz")} == {"compases": 8, "base": 4, "bajo": 4, "sale": 8, "entra": 0, "calla": 1, "voz": 8}
    assert list(dict.fromkeys(etapas)) == ["abre", "escucha", "reconoce", "mide"]
    assert not (tmp_path / "salidas" / "leyendo").exists()
    json.dumps(r)                            # solo números y nombres: cabe en una línea del diario


def test_dice_en_que_minutos_suena_algo_que_no_esta():
    """Así la persona sabe qué canciones le conviene agregar."""
    assert maestros.tramos_en_palabras([[65, 190], [3700, 3900]]) == "1:05 a 3:10, 1:01:40 a 1:05:00"
    assert maestros.tramos_en_palabras([[0, 60]] * 10).endswith("0:00 a 1:00 y 2 más")


def test_un_archivo_que_no_es_musica_se_dice_y_no_para_a_los_demas(cfg, tmp_path):
    from dj_auto import audio as au

    malo = tmp_path / "roto.mp3"
    malo.write_bytes(b"esto no es musica")
    with pytest.raises(au.ErrorAudio):
        maestros.leer_mezcla(cfg, malo, [], None, None)
