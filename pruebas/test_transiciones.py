"""Cada queja del usuario al escuchar, convertida en una prueba. No usan modelos: son rápidas."""

import numpy as np
import pytest
from conftest import FS

from dj_auto import config
from dj_auto.huella import ganchos, voz
from dj_auto.motor import medir
from dj_auto.motor.matriz import ambiente
from dj_auto.tecnicas import base, piezas
from dj_auto.tecnicas.voz_sobre_ritmo import VozSobreRitmo

REGLAS = {"voces_juntas_beats": 2, "bajos_juntos_beats": 0.5, "separacion_ms": 20, "tempo_max": 0.08, "salto_db": 3,
          "salto_intencional_db": 8, "mezcla_min_s": 2, "opaco_s": 2.5, "vacio_s": 1.5, "hueco_s": 0.35,
          "frase_cortada_s": 1.0}


def test_los_limites_de_estas_pruebas_son_los_del_programa():
    reglas = config.cargar()["reglas"]
    assert {k: reglas[k] for k in REGLAS} == REGLAS


def musica(s: float, semilla: int = 0) -> np.ndarray:
    """Ruido parejo en las cuatro capas: tiene graves y agudos en todo momento."""
    return np.random.default_rng(semilla).normal(0, 0.05, (4, int(s * FS), 2)).astype(np.float32)


def mezcla(cambia=None, dura_s: float = 10.0) -> medir.Mezcla:
    a, b, en = musica(50, 1), musica(50, 2), int((20 + dura_s) * FS)
    a *= base.curva(a.shape[1], [(20 * FS, 1), (max(20 * FS + 1, en), 0)])
    b *= base.curva(b.shape[1], [(20 * FS, 0), (max(20 * FS + 1, en), 1)])
    if cambia:
        cambia(a, b)
    return medir.Mezcla(a=a, b=b, a_cruda=a[0], b_cruda=b[0], inicio=20 * FS, entrada=en, fin=en, beat=0.6 * FS)


def rotas(m) -> str:
    bien = {"voces_juntas_beats": 0, "bajos_juntos_beats": 0, "separacion_ms": 5, "salto_db": 0, "pico": 0.5, "clics_en": []}
    return " ".join(medir.reglas_rotas(bien | medir.cuerpo(m), m, REGLAS))


def test_una_mezcla_normal_no_se_rechaza():
    assert rotas(mezcla()) == ""


def test_rechaza_lo_brusco_lo_opaco_y_lo_vacio():
    from scipy.signal import butter, sosfilt

    assert "brusco" in rotas(mezcla(dura_s=0.5))

    def opaca(a, b):
        for x in (a, b):
            x[:, 20 * FS: 30 * FS] = sosfilt(butter(4, 1500, "lowpass", fs=FS, output="sos"), x[:, 20 * FS: 30 * FS], axis=1)
    assert "opaco" in rotas(mezcla(opaca))

    def vacia(a, b):
        for x in (a, b):
            x[:, 23 * FS: 28 * FS] *= 0.2
    assert "vacío" in rotas(mezcla(vacia))


def test_un_loop_que_pierde_graves_no_se_confunde_con_uno_opaco():
    from scipy.signal import butter, sosfilt

    def fina(a, b):
        for x in (a, b):
            x[:, 20 * FS: 30 * FS] = sosfilt(butter(2, 300, "highpass", fs=FS, output="sos"), x[:, 20 * FS: 30 * FS], axis=1)
    assert medir.cuerpo(mezcla(fina))["opaco_s"] == 0


def test_no_se_va_justo_antes_de_su_coro():
    h = {"coros_seguros": True, "hits": np.array([[16, 24, 1.0], [40, 48, 1.0]]), "frag_compas": np.arange(60)}
    p = ganchos.promete_coro(h, 0)
    assert p[8:16].all() and p[32:40].all()          # la gente ya espera el coro
    assert not p[7] and not p[16] and not p[24] and not p[48:].any()
    seguidos = h | {"hits": np.array([[16, 24, 1.0], [28, 36, 1.0]])}
    assert not ganchos.promete_coro(seguidos, 0)[24]   # recién completó uno: puede irse aunque venga otro


def test_voz_sobre_ritmo_cuida_el_coro_en_sus_dos_cortes():
    assert VozSobreRitmo().suelta_a(32) == (0, 32)     # la música de A se va primero, no solo su voz


def cancion(golpe_db: float, dibujo: tuple, densidad: float) -> dict:
    n, frag = 160, np.arange(0, 144, 4)
    p = np.zeros((len(frag), 4, 32))
    p[:, :, list(dibujo)] = 1
    return {"frag": frag, "db": np.tile([golpe_db, -20.0, -20.0, -20.0], (n, 1)), "energia": np.full(n, -12.0 + golpe_db / 10),
            "lufs": -12.0, "f_patron": p, "f_densidad": np.full(len(frag), densidad)}


def test_el_ambiente_prefiere_seguir_el_mismo_movimiento():
    a = cancion(-15, (0, 6, 8, 14, 16, 22, 24, 30), 0.3)
    igual, caida, otro = a, cancion(-30, (0, 6, 8, 14, 16, 22, 24, 30), 0.1), cancion(-8, (0, 4, 8, 12, 16, 20, 24, 28), 0.7)
    k = 10, 10
    valor = lambda b: ambiente(a, b, 0, 0)[k]
    assert valor(igual) > 0.95 and valor(igual) > valor(otro) + 0.2 and valor(igual) > valor(caida) + 0.2


def test_piezas_sin_clics_y_en_su_lugar():
    z, beat = np.random.default_rng(0), 0.6 * FS
    s = piezas.subida(int(8 * beat), 0.1, z)
    cuarto = len(s) // 4
    fuerza = [float(np.sqrt((s[k * cuarto: (k + 1) * cuarto] ** 2).mean())) for k in range(4)]
    assert fuerza == sorted(fuerza) and np.abs(s[[0, -1]]).max() < 1e-6 and fuerza[-1] == pytest.approx(0.1, rel=0.05)

    r = piezas.repeticion(musica(1)[0], beat)
    assert len(r) == round(4 * beat) and np.abs(r[0]).max() < 1e-6

    t = np.arange(10 * FS) / FS
    x = np.repeat(np.sin(2 * np.pi * 200 * t)[:, None], 2, 1).astype(np.float32)
    y = x.copy()
    piezas.freno(y, 4 * FS, 5 * FS)
    assert np.array_equal(y[: 4 * FS], x[: 4 * FS]) and np.array_equal(y[5 * FS:], x[5 * FS:]) and np.abs(y[5 * FS - 2]).max() < 0.01
    cruces = lambda v: int((np.diff(np.sign(v[:, 0])) != 0).sum())
    assert cruces(y[int(4.75 * FS): 5 * FS]) < 0.4 * cruces(y[4 * FS: int(4.25 * FS)])   # cada vez más grave


def test_la_base_en_vuelta_cae_en_cada_compas():
    marcas = np.round(np.cumsum([0.5 * FS] + [2.4 * FS + d for d in (3, -5, 8, 0, -4, 2)])).astype(int)
    x = np.zeros((2, marcas[-1] + FS, 2), np.float32)
    for c, p in enumerate(marcas[:-1]):
        x[:, p + 400: p + 900] = 0.1 * (c + 1)
    antes = x.copy()
    piezas.base_en_vuelta(x, marcas, 2, 6)
    assert np.array_equal(x[:, : marcas[2]], antes[:, : marcas[2]]) and np.array_equal(x[:, marcas[6]:], antes[:, marcas[6]:])
    for c in range(2, 6):
        assert x[0, marcas[c] + 600, 0] == pytest.approx(0.1 * (c % 2 + 1), abs=1e-3)


def test_la_base_del_coro_sigue_aunque_la_cancion_se_apague():
    from types import SimpleNamespace

    beat, n = 0.6, 64
    t = 1 + np.arange(n) * beat
    x = np.zeros((4, int((t[-1] + 2) * FS), 2), np.float32)
    golpe = np.random.default_rng(0).normal(0, 0.2, (int(0.05 * FS), 2)).astype(np.float32)
    for s in t[:40]:   # la batería calla desde el beat 40
        x[0, int(s * FS): int(s * FS) + len(golpe)] += golpe
    db = np.full((n, 4), -80.0)
    db[:40, 0] = -20
    db[32:40, 0] = -26   # los dos últimos compases vienen flojos
    a = SimpleNamespace(huella={"tiempos": t, "db": db}, capas=x)
    assert piezas.mejor_vuelta(a.huella, 40) == 16
    y, rejilla = x[:2].copy(), t[40:64] * FS   # el puente empieza donde se apaga
    piezas.base_del_coro(a, 40, 16, rejilla, y, 5)
    piezas.base_en_vuelta(y, np.round(rejilla[::4]).astype(int), 2, 5)
    assert np.array_equal(y[:, : int(rejilla[0])], x[:2, : int(rejilla[0])])
    for s in t[40:60]:
        p = int(s * FS)
        assert np.abs(y[0, p: p + 2000]).max() > 0.2, s      # hay golpe en cada beat del puente


# El usuario pidió que la voz de B se entienda mejor al entrar (Vivir Mi Vida → La Vida Es Un Carnaval)

def con_voz(nivel_a: float) -> medir.Mezcla:
    """B canta del segundo 24 al 28, antes de quedar al frente en el 30. La melodía de A suena a `nivel_a` hasta ahí."""
    a, b = np.zeros((2, 4, 40 * FS, 2), np.float32)
    ruido = lambda i, s=0.05: np.random.default_rng(i).normal(0, s, (40 * FS, 2)).astype(np.float32)
    a[0, : 30 * FS], a[2, : 30 * FS] = ruido(1, 0.02)[: 30 * FS], ruido(2, nivel_a)[: 30 * FS]
    b[3, 24 * FS: 28 * FS], b[0, 30 * FS:], b[2, 30 * FS:] = ruido(3)[24 * FS: 28 * FS], ruido(4)[30 * FS:], ruido(5)[30 * FS:]
    return medir.Mezcla(a=a, b=b, a_cruda=a.sum(0), b_cruda=b.sum(0), inicio=20 * FS, entrada=30 * FS, fin=30 * FS, beat=0.5 * FS)


def test_la_voz_de_b_se_entiende_sobre_la_melodia_de_a():
    cfg, m, igual = config.cargar(), con_voz(0.06), con_voz(0.06)
    baja = base.aclarar_voz(m, cfg)
    assert 3 < baja <= cfg["motor"]["voz_cede_db"]
    nivel = lambda x, s: float(np.sqrt((x[int(s * FS): int((s + 1) * FS)] ** 2).mean()))
    assert nivel(m.a[2], 26) < 0.7 * nivel(igual.a[2], 26)                     # cede mientras B canta
    assert np.array_equal(m.a[2, : 20 * FS], igual.a[2, : 20 * FS]) and nivel(m.a[2], 21) == pytest.approx(nivel(igual.a[2], 21))
    for capa in (0, 1, 3):                                                     # ni el ritmo ni las voces se tocan
        assert np.array_equal(m.a[capa], igual.a[capa]) and np.array_equal(m.b[capa], igual.b[capa])
    volumen = m.a[2, 20 * FS: 30 * FS, 0] / np.where(np.abs(igual.a[2, 20 * FS: 30 * FS, 0]) < 1e-3, np.nan, igual.a[2, 20 * FS: 30 * FS, 0])
    assert np.nanmax(np.abs(np.diff(volumen))) < 0.001                         # sin escalones


def test_si_la_voz_ya_se_entiende_no_se_toca_nada():
    m, igual = con_voz(0.01), con_voz(0.01)
    assert base.aclarar_voz(m, config.cargar()) == 0 and np.array_equal(m.a, igual.a)


def cantando(s: float = 20.0) -> np.ndarray:
    """Una voz que canta 2 s y calla 1 s, desde el segundo 0: frases en 0-2, 3-5, 6-8, 9-11..."""
    t = np.arange(int(s * FS)) / FS
    y = 0.1 * sum(np.sin(2 * np.pi * 220 * k * t) / k for k in (1, 2, 3)) * ((t % 3) < 2)
    return np.stack([y, y], 1).astype(np.float32)


def test_se_oye_cuando_una_frase_se_corta_a_medias():
    """Queja repetida al escuchar: la voz se apaga con la frase a medias, o la otra entra con la suya ya empezada."""
    h, beat = config.cargar()["huella"], 0.6
    cruda = cantando()
    umbral = voz.umbral(medir._db(cruda), h)
    calla = lambda x, s: x * base.curva(len(x), [(int(s * FS), 1), (int(s * FS) + 1, 0)])
    abre = lambda x, s: x * base.curva(len(x), [(int(s * FS), 0), (int(s * FS) + 1, 1)])
    corte = lambda x, s, **k: medir.frase_cortada(x, (abre if k.get("entra") else calla)(x, s), umbral, h, beat, **k)
    assert corte(cruda, 7.0) == pytest.approx(1.0, abs=0.1)                  # A pierde el último segundo de su frase
    assert corte(cruda, 8.5) == 0.0                                          # se calla entre dos frases
    assert corte(cruda, 7.0, entra=True) == pytest.approx(1.0, abs=0.1)      # B se oye cuando ya iba
    assert corte(cruda, 8.5, entra=True) == 0.0
    assert medir.frase_cortada(None, cruda, umbral, h, beat) == 0.0          # sin la voz cruda no opina
    respira = cruda.copy()
    respira[int(7.0 * FS): int(7.2 * FS)] = 0                                # una respiración de 0,2 s no termina la frase
    assert corte(respira, 7.1) == pytest.approx(1.0, abs=0.1)
    roce = calla(cruda, 5.5)
    roce[int(6.0 * FS): int(6.03 * FS)] = cruda[int(6.0 * FS): int(6.03 * FS)]   # un eco que coincide 30 ms con el arranque de la frase siguiente
    assert medir.frase_cortada(cruda, roce, umbral, h, beat) == 0.0              # falta desde la última sílaba oída hasta el fin de la frase


def test_una_frase_cortada_rompe_la_regla():
    m = mezcla()
    bien = {"voces_juntas_beats": 0, "bajos_juntos_beats": 0, "separacion_ms": 5, "salto_db": 0, "pico": 0.5, "clics_en": []} | medir.cuerpo(m)
    rotas_ = lambda **k: " ".join(medir.reglas_rotas(bien | k, m, REGLAS))
    assert rotas_(frase_cortada_a_s=0.8, frase_cortada_b_s=0.5) == ""
    assert "la voz de A pierde 2.5 s de su frase" in rotas_(frase_cortada_a_s=2.5)
    assert "la voz de B entra con 1.5 s de su frase ya cantados" in rotas_(frase_cortada_b_s=1.5)
