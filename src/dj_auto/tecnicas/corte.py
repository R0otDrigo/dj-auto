"""Corte en el uno: A termina y B entra en el primer tiempo."""

import numpy as np

from dj_auto.tecnicas import base as t


class Corte(t.Tecnica):
    nombre = "corte en el uno"
    descripcion = "A termina su frase y B entra de golpe en el primer tiempo"

    def requisitos(self, a, b, m, largo, reglas):
        return {
            "A sale en medio de una frase cantada": t.salida_limpia(a)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, 8)[:, None] & t.cabe(b, 0, 32)[None],
        }

    def factores(self, a, b, m, largo):
        # Si B ya venía cantando justo antes, el corte se come el inicio de su frase
        entrada = np.where(t.salida_limpia(b), 1.0, 0.3)[None]
        return {"ritmo": m.ritmo, "armonia": 0.4 + 0.6 * m.armonia, "frase": m.frase,
                "energia": m.energia, "voz": np.broadcast_to(entrada, m.ritmo.shape)}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, ent, origen, paso = t.preparar_salida(a, i, 0, cfg)
        cruda = t.tramo_a(a, origen, total)
        xb = t.tramo_b(b, int(b.huella["frag"][j]), np.array([ent]), total, cfg) * t.igualar(a, b)
        return t.Mezcla(
            a=cruda * t.cambio(total, ent, False), b=xb, a_cruda=cruda[:3].sum(0), b_cruda=xb[:3].sum(0),
            inicio=ini, entrada=ent, fin=ent, beat=paso, uniones=[ent],
        )
