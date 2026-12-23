"""Voz sobre ritmo: la voz de A sigue sobre el acompañamiento de B."""

import numpy as np

from dj_auto.motor.estirar import tramo
from dj_auto.tecnicas import base as t


class VozSobreRitmo(t.Tecnica):
    nombre = "voz sobre ritmo"
    descripcion = "La voz de A sigue cantando sobre el ritmo de B y después entra la voz de B"
    largos = (16, 32)
    mezcla_larga = True

    def requisitos(self, a, b, m, largo, reglas):
        return {
            "tempo demasiado distinto": np.abs(m.tempo) <= reglas["tempo_max"],
            "A casi no canta en ese tramo": (t.voz_media(a, 0, largo) >= 0.5)[:, None],
            "la voz de A se cortaría al salir": t.salida_limpia(a, largo)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 8)[:, None] & t.cabe(b, 0, largo + 32)[None],
            "la cuenta del compás se rompe": t.compas_regular(a, largo)[:, None] & t.compas_regular(b, largo)[None],
        }

    def factores(self, a, b, m, largo):
        entra = np.where(t.salida_limpia(b, largo), 1.0, 0.4)[None] * (1 - 0.4 * t.voz_media(b, 0, largo))[None]
        return {"ritmo": m.ritmo, "armonia": m.armonia_voz, "frase": m.frase, "energia": m.energia,
                "voz": 0.5 * np.minimum(1, t.voz_media(a, 0, largo) + 0.2)[:, None] + 0.5 * entra}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, fin, origen, paso = t.preparar_salida(a, i, largo, cfg)
        k = int(a.huella["frag"][i])
        rejilla = t.muestras_beats(a.huella)[k: k + largo + 1] - origen
        cruda = t.tramo_a(a, origen, total)
        xb = t.tramo_b(b, int(b.huella["frag"][j]), rejilla, total, cfg) * t.igualar(a, b)
        ya, yb = cruda.copy(), xb.copy()
        ya[:3] *= t.cambio(total, ini, False)
        semitonos = int(m.semitonos[i, j])
        if semitonos:
            voz = ya[t.VOZ].T
            nueva = tramo(voz, ini, fin, fin - ini, 0, semitonos)
            cruce = t.cambio(total, ini, True)
            ya[t.VOZ] *= 1 - cruce
            ya[t.VOZ, ini:fin] += nueva.T * cruce[ini:fin]
        ya[t.VOZ] *= t.cambio(total, fin, False)
        yb[t.VOZ] *= t.cambio(total, fin, True)
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=xb[:3].sum(0), inicio=ini, entrada=fin, fin=fin,
                        beat=paso, juntas=(ini, fin), uniones=[ini, fin],
                        notas=[f"Voz de A transpuesta {semitonos:+d} semitonos"] if semitonos else [])
