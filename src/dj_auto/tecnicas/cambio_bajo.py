"""Cambio de bajo: suenan juntas y los graves pasan de A a B en un primer tiempo."""

import numpy as np

from dj_auto.tecnicas import base as t


class CambioBajo(t.Tecnica):
    nombre = "cambio de bajo"
    descripcion = "Las dos suenan juntas y a la mitad los graves pasan de A a B"
    largos = (16, 32)
    mezcla_larga = True

    def cruce(self, largo):
        return largo // 2, largo // 2

    def requisitos(self, a, b, m, largo, reglas):
        medio = largo // 2
        return {
            "tempo demasiado distinto": np.abs(m.tempo) <= reglas["tempo_max"],
            "la voz de A se cortaría en el cambio": t.salida_posible(a, medio)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 8)[:, None] & t.cabe(b, 0, largo + 32)[None],
            "la cuenta del compás se rompe": t.compas_regular(a, largo)[:, None] & t.compas_regular(b, largo)[None],
        }

    def factores(self, a, b, m, largo):
        # La voz de B toma el lugar de la de A antes de que cambien los graves
        medio = largo // 2
        entra = np.where(t.salida_limpia(b, medio), 1.0, 0.4)
        sale = 1 - 0.6 * t.voz_media(a, medio, largo)
        return {"ritmo": m.ritmo, "armonia": m.armonia, "frase": m.frase, "energia": m.energia,
                "voz": 0.2 * entra[None] + 0.2 * sale[:, None] + 0.6 * t.valor_relevo(a, b, medio, medio)}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, fin, origen, paso = t.preparar_salida(a, i, largo, cfg)
        k = int(a.huella["frag"][i])
        rejilla = t.muestras_beats(a.huella)[k: k + largo + 1] - origen
        medio = int(round(rejilla[largo // 2]))
        cruda = t.tramo_a(a, origen, total)
        e = t.colocar_b(a, b, i, j, k, largo, origen, total, m, cfg)
        xb = t.anticipar(a, b, cruda, e, ini, m.armonia[i, j], paso, cfg, voz="nada")
        antes, despues = t.cambio(total, medio, False), t.cambio(total, medio, True)
        # Volúmenes con potencia casi constante mientras suenan las dos
        va = t.curva(total, [(ini, 1), (rejilla[largo // 4], 0.88), (medio, 0.8), (fin, 0)])
        vb = t.curva(total, [(e.desde, 0.6), (ini, 0.6), (medio, 0.8), (fin, 1)])
        ya, yb = cruda * va, xb * vb
        ya[t.BATERIA] = ya[t.BATERIA] * antes + t.sin_graves(ya[t.BATERIA]) * despues
        # El filtro se reparte hacia atrás en el tiempo: se corta otra vez para no adelantar golpes
        yb[t.BATERIA] = t.sin_graves(yb[t.BATERIA]) * antes * t.cambio(total, ini, True) + yb[t.BATERIA] * despues
        for capa in (t.BAJO, t.VOZ):
            ya[capa] *= antes
        yb[t.BAJO] *= despues
        t.callar_arranque(a, ya, medio, origen, paso, cfg)
        sale, entra, e.canta = t.relevo(a, b, ya[t.VOZ], e.cruda[t.VOZ], e.desde, medio, paso, cfg)
        ya[t.VOZ] *= sale
        yb[t.VOZ] = e.cruda[t.VOZ] * np.maximum(vb, 0.8) * entra
        db = t.dar_cuerpo(yb, cruda, medio, paso, cfg)
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_voz=cruda[3], b_voz=e.cruda[3], a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=e.desde, entrada=medio, fin=fin,
                        beat=paso, colocada=e, juntas=(e.desde, fin), uniones=[ini, medio, fin], notas=t.nota_anticipo(e) + t.nota_cuerpo(db))
