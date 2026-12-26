"""Voz sobre ritmo: la voz de A sigue sobre el acompañamiento de B."""

import numpy as np

from dj_auto.motor.estirar import tramo
from dj_auto.tecnicas import base as t


class VozSobreRitmo(t.Tecnica):
    nombre = "voz sobre ritmo"
    descripcion = "La voz de A sigue cantando sobre el ritmo de B y después entra la voz de B"
    largos = (16, 32)
    mezcla_larga = True

    def cruce(self, largo):
        return largo, largo

    def suelta_a(self, largo):
        return 0, largo   # primero se va su música y después su voz

    def requisitos(self, a, b, m, largo, reglas):
        return {
            "tempo demasiado distinto": np.abs(m.tempo) <= reglas["tempo_max"],
            "A casi no canta en ese tramo": (t.voz_media(a, 0, largo) >= 0.5)[:, None],
            "la voz de A se cortaría al salir": t.salida_posible(a, largo)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 8)[:, None] & t.cabe(b, 0, largo + 32)[None],
            "la cuenta del compás se rompe": t.compas_regular(a, largo)[:, None] & t.compas_regular(b, largo)[None],
        }

    def factores(self, a, b, m, largo):
        entra = t.valor_relevo(a, b, largo, largo)
        return {"ritmo": m.ritmo, "armonia": m.armonia_voz, "frase": m.frase, "energia": m.energia,
                "voz": 0.5 * np.minimum(1, t.voz_media(a, 0, largo) + 0.2)[:, None] + 0.5 * entra}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, fin, origen, paso = t.preparar_salida(a, i, largo, cfg)
        k = int(a.huella["frag"][i])
        cruda = t.tramo_a(a, origen, total)
        e = t.colocar_b(a, b, i, j, k, largo, origen, total, m, cfg)
        ya = cruda.copy()
        ya[:3] *= t.cambio(total, ini, False)
        t.soltar(ya, cruda, ini, paso, m.armonia[i, j], cfg)
        semitonos = int(m.semitonos[i, j])
        if semitonos:
            voz = ya[t.VOZ].T
            nueva = tramo(voz, ini, fin, fin - ini, 0, semitonos)
            cruce = t.cambio(total, ini, True)
            ya[t.VOZ] *= 1 - cruce
            ya[t.VOZ, ini:fin] += nueva.T * cruce[ini:fin]
        ya[t.VOZ] *= t.cambio(total, fin, False)
        t.callar_arranque(a, ya, fin, origen, paso, cfg)
        # La voz de A manda en este pasaje: del anticipo solo se oye la melodía de B
        yb = t.anticipar(a, b, ya, e, ini, m.armonia[i, j], paso, cfg, voz="nada")
        # Al final, la voz de B releva a la de A en cuanto esta termina una frase
        sale, entra, e.canta = t.relevo(a, b, ya[t.VOZ], e.cruda[t.VOZ], fin - int(16 * paso), fin, paso, cfg)
        ya[t.VOZ] *= sale
        yb[t.VOZ] = e.cruda[t.VOZ] * entra
        db = t.dar_cuerpo(yb, cruda, ini, paso, cfg)
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_voz=cruda[3], b_voz=e.cruda[3], a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=e.desde, entrada=fin, fin=fin,
                        beat=paso, colocada=e, juntas=(e.desde, fin), uniones=[ini, fin],
                        notas=t.nota_anticipo(e) + t.nota_cuerpo(db) + ([f"Voz de A transpuesta {semitonos:+d} semitonos"] if semitonos else []))
