"""Caída en el uno: A se queda sin bombo ni bajo, sube la tensión con B asomada, y la base de B cae en su primer tiempo.

A no se corta: su percusión aguda y su melodía siguen sonando durante la subida y se apagan bajo B después de la caída.
"""

import zlib

import numpy as np

from dj_auto.tecnicas import base as t
from dj_auto.tecnicas import piezas
from dj_auto.tecnicas.fusion import cierres_de
from dj_auto.tecnicas.inventada import barrido


CIERRA = 8     # beats de la subida en que A todavía puede terminar su frase


def _cierre(h: dict) -> np.ndarray:
    """Beats que le faltan a A, desde cada fragmento, para terminar la frase tal como se oye. 0 si puede callar ya."""
    return np.array([cierres_de(h, int(k), CIERRA, oidas=True).min(initial=99) for k in h["frag"]])


class Caida(t.Tecnica):
    nombre = "caída en el uno"
    descripcion = "A se queda sin bombo ni bajo, sube la tensión y la base completa de B cae en su primer tiempo"
    largos = (16,)

    def cruce(self, largo):
        return 0, 0  # A termina su frase al empezar la subida y B cae en su fragmento

    def requisitos(self, a, b, m, largo, reglas):
        n = b["frag"][:, None] + np.arange(4)
        cae = b["db"][np.minimum(n, len(b["db"]) - 1)][:, :, [t.BATERIA, t.BAJO]].mean(1)
        piso = np.percentile(b["db"][:, [t.BATERIA, t.BAJO]], 30, axis=0)
        return {
            "tempo demasiado distinto": np.abs(m.tempo) <= reglas["tempo_max"],
            "la frase de A no cabe antes de la caída": (_cierre(a) <= CIERRA)[:, None],
            "B no trae batería y bajo para la caída": (cae > piso).all(1)[None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 8)[:, None] & t.cabe(b, 16, 40)[None],
            "la cuenta del compás se rompe": t.compas_regular(a, largo + 8)[:, None] & t.compas_regular(b, 32)[None],
        }

    def factores(self, a, b, m, largo):
        fuerte = np.clip((b["f_energia"] - np.median(b["f_energia"])) / 6 + 0.6, 0, 1)[None]
        entrada = np.where(t.salida_limpia(b), 1.0, 0.3)[None]
        return {"ritmo": m.ritmo, "armonia": m.armonia, "frase": m.frase, "energia": np.broadcast_to(fuerte, m.ritmo.shape),
                "voz": 0.3 * entrada + 0.7 * np.minimum(1, t.voz_media(b, -16, 0) * 2)[None]}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, ent, origen, paso = t.preparar_salida(a, i, largo, cfg)
        k = int(a.huella["frag"][i])
        cruda, armonia, regla = t.tramo_a(a, origen, total), float(m.armonia[i, j]), cfg["reglas"]
        azar = np.random.default_rng(zlib.crc32(f"{a.id}{b.id}{i}-{j}-{largo}-{self.nombre}".encode()))
        e = t.colocar_b(a, b, i, j, k + largo, 8, origen, total, m, cfg)
        base = cruda.copy()
        if termina := float(_cierre(a.huella)[i]):
            base[t.VOZ] *= t.cambio(total, int(ini + (termina * paso) + 0.05 * t.FS), False, int(0.04 * t.FS))
        else:
            base[t.VOZ] *= t.cambio(total, ini, False)
            t.callar_arranque(a, base, ini, origen, paso, cfg)
        yb = t.anticipar(a, b, base, e, ent, armonia, paso, cfg)
        # El tramo sin bombo ni bajo dura lo que la mezcla aguante sin vaciarse
        for sin_base in cfg["motor"]["caida_beats"]:
            quita = int(round(ent - sin_base * paso))
            tiene, falta = t.cambio(total, quita, False), t.cambio(total, quita, True) * t.cambio(total, ent, False)
            ya = base.copy()
            ya[t.BATERIA] = t.ceder_graves(base[t.BATERIA], tiene, falta, quita, ent, 200)
            ya[t.BAJO] *= tiene
            ya[t.MELODIA] = barrido(base[t.MELODIA], quita, ent, "sube", ent) * t.cambio(total, ent, False)
            if self._aguanta(ya, yb, quita, ent, int(4 * paso)):
                break
        fuerza = float(np.sqrt(((ya + yb)[:, quita: ent].sum(0) ** 2).mean()))
        yb[t.MELODIA, quita: ent] += piezas.subida(ent - quita, 0.3 * fuerza, azar)
        marcas = np.round(np.linspace(ini, ent, largo // 4 + 1)).astype(int)
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        fader = t.nivelar(ya, yb, marcas, largo // 4, regla["salto_db"])
        ya *= fader
        yb *= fader
        fin = t.soltar(ya, cruda, ent, paso, armonia, cfg)     # nadie corta a A: su percusión y su melodía se apagan bajo B
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_voz=cruda[3], b_voz=e.cruda[3], a_golpes=cruda[0], b_golpes=e.cruda[0],
                        inicio=min(ini, e.desde), entrada=ent, fin=fin, beat=paso, colocada=e, juntas=(e.desde if e.beats else ent, fin), uniones=[ini, quita, ent],
                        notas=[f"A queda {sin_base} beats sin bombo ni bajo y la base de B cae en su primer tiempo", *t.nota_anticipo(e), *t.nota_cuerpo(db)],
                        receta={"sin_base": sin_base})

    @staticmethod
    def _aguanta(ya: np.ndarray, yb: np.ndarray, desde: int, hasta: int, compas: int) -> bool:
        """El fader recupera hasta 6 dB: con más caída que eso, el tramo quedaría vacío."""
        from dj_auto.analisis.volumen import nivel, ponderar

        y = ponderar(ya[:, max(0, desde - compas): hasta].sum(0) + yb[:, max(0, desde - compas): hasta].sum(0), t.FS) ** 2
        n = min(compas, desde)
        return nivel(y[:n]) - nivel(y[n:]) <= 8
