"""Corte en el uno: A termina y B entra en el primer tiempo."""

import numpy as np

from dj_auto.tecnicas import base as t


class Corte(t.Tecnica):
    nombre = "corte en el uno"
    descripcion = "A termina su frase y B entra de golpe en el primer tiempo"

    def viable(self, a, b, i, j, largo, cfg):
        return t.hay_anticipo(a, b, i, j, cfg)   # sin oír antes a B, el corte se siente brusco

    def requisitos(self, a, b, m, largo, reglas):
        return {
            "A sale en medio de una frase cantada": t.salida_posible(a)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, 8)[:, None] & t.cabe(b, 0, 32)[None],
        }

    def factores(self, a, b, m, largo):
        # Si B ya venía cantando justo antes, el corte se come el inicio de su frase
        entrada = np.where(t.salida_limpia(b), 1.0, 0.3)[None]
        return {"ritmo": m.ritmo, "armonia": 0.4 + 0.6 * m.armonia, "frase": m.frase,
                "energia": m.energia, "voz": 0.3 * entrada + 0.7 * t.valor_relevo(a, b, 0, 0)}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, ent, origen, paso = t.preparar_salida(a, i, 0, cfg)
        cruda = t.tramo_a(a, origen, total)
        n = cfg["motor"]["soltar_beats"] if t.beats_anticipo(a, b, i, j, int(a.huella["frag"][i]), m, cfg) else 0
        e = t.colocar_b(a, b, i, j, int(a.huella["frag"][i]), n, origen, total, m, cfg)
        ya = cruda * t.cambio(total, ent, False)
        t.callar_arranque(a, ya, ent, origen, paso, cfg)
        yb = t.anticipar(a, b, ya, e, ent, m.armonia[i, j], paso, cfg)
        # Solo si las dos van al mismo tempo; si no, la cola de A quedaría fuera de ritmo
        fin = t.soltar(ya, cruda, ent, paso, m.armonia[i, j], cfg) if n else ent
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        return t.Mezcla(
            a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=e.desde, entrada=ent, fin=fin,
            beat=paso, colocada=e, juntas=(e.desde, fin) if e.beats else None, uniones=[ent], notas=t.nota_anticipo(e) + t.nota_cuerpo(db),
        )
