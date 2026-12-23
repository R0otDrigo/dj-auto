"""Cambio de bajo: suenan juntas y los graves pasan de A a B en un primer tiempo."""

import numpy as np

from dj_auto.tecnicas import base as t


class CambioBajo(t.Tecnica):
    nombre = "cambio de bajo"
    descripcion = "Las dos suenan juntas y a la mitad los graves pasan de A a B"
    largos = (16, 32)
    mezcla_larga = True

    def requisitos(self, a, b, m, largo, reglas):
        medio = largo // 2
        return {
            "tempo demasiado distinto": np.abs(m.tempo) <= reglas["tempo_max"],
            "la voz de A se cortaría en el cambio": t.salida_limpia(a, medio)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 8)[:, None] & t.cabe(b, 0, largo + 32)[None],
            "la cuenta del compás se rompe": t.compas_regular(a, largo)[:, None] & t.compas_regular(b, largo)[None],
        }

    def factores(self, a, b, m, largo):
        # La voz de B se calla hasta el cambio: es mejor si no estaba cantando ahí
        medio = largo // 2
        entra = np.where(t.salida_limpia(b, medio), 1.0, 0.4) * (1 - 0.6 * t.voz_media(b, 0, medio))
        sale = 1 - 0.6 * t.voz_media(a, medio, largo)
        return {"ritmo": m.ritmo, "armonia": m.armonia, "frase": m.frase, "energia": m.energia,
                "voz": 0.5 * entra[None] + 0.5 * sale[:, None]}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, fin, origen, paso = t.preparar_salida(a, i, largo, cfg)
        k = int(a.huella["frag"][i])
        rejilla = t.muestras_beats(a.huella)[k: k + largo + 1] - origen
        medio = int(round(rejilla[largo // 2]))
        cruda = t.tramo_a(a, origen, total)
        xb = t.tramo_b(b, int(b.huella["frag"][j]), rejilla, total, cfg) * t.igualar(a, b)
        antes, despues = t.cambio(total, medio, False), t.cambio(total, medio, True)
        # Volúmenes con potencia casi constante mientras suenan las dos
        va = t.curva(total, [(ini, 1), (rejilla[largo // 4], 0.88), (medio, 0.8), (fin, 0)])
        vb = t.curva(total, [(ini, 0), (rejilla[largo // 4], 0.6), (medio, 0.8), (fin, 1)])
        ya, yb = cruda * va, xb * vb
        ya[t.BATERIA] = ya[t.BATERIA] * antes + t.sin_graves(ya[t.BATERIA]) * despues
        yb[t.BATERIA] = t.sin_graves(yb[t.BATERIA]) * antes + yb[t.BATERIA] * despues
        for capa in (t.BAJO, t.VOZ):
            ya[capa] *= antes
            yb[capa] *= despues
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=xb[:3].sum(0), inicio=ini, entrada=medio, fin=fin,
                        beat=paso, juntas=(ini, fin), uniones=[ini, medio, fin])
