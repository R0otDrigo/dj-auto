"""Loop que se acorta: la base de A se queda dando vueltas mientras B se asoma, se acorta al final y cae B."""

import numpy as np

from dj_auto.tecnicas import base as t

PATRON = (4, 4, 4, 1, 1, 0.5, 0.5, 0.25, 0.25, 0.25, 0.25)  # suma 16 beats
COMPLETOS = 3   # las vueltas largas suenan enteras: quitarles graves deja la mezcla opaca


class Loop(t.Tecnica):
    nombre = "loop que se acorta"
    descripcion = "La base de A se queda dando vueltas mientras B se asoma; al final se acorta y cae B"
    largos = (16,)

    def cruce(self, largo):
        return 0, 0  # A termina su frase antes del loop y B cae en su fragmento

    def requisitos(self, a, b, m, largo, reglas):
        n = a["frag"][:, None] + np.arange(4)
        bateria = a["db"][n, t.BATERIA].mean(1) > np.percentile(a["db"][:, t.BATERIA], 30)
        return {
            "A sale en medio de una frase cantada": t.salida_posible(a)[:, None],
            "el tramo de A no tiene batería para el loop": bateria[:, None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 8)[:, None] & t.cabe(b, 0, 32)[None],
        }

    def factores(self, a, b, m, largo):
        # El loop prepara una caída: conviene que B entre con energía y en un inicio de sección
        fuerte = np.clip((b["f_energia"] - np.median(b["f_energia"])) / 6 + 0.6, 0, 1)[None]
        entrada = np.where(t.salida_limpia(b), 1.0, 0.3)[None]
        return {"ritmo": m.ritmo, "armonia": 0.5 + 0.5 * m.armonia, "frase": m.frase,
                "energia": np.broadcast_to(fuerte, m.ritmo.shape), "voz": 0.3 * entrada + 0.7 * np.minimum(1, t.voz_media(b, -16, 0) * 2)[None]}

    def render(self, a, b, i, j, largo, m, cfg):
        total, ini, ent, origen, paso = t.preparar_salida(a, i, largo, cfg)
        cruda = t.tramo_a(a, origen, total)
        ya = cruda * t.cambio(total, ini, False)
        t.callar_arranque(a, ya, ini, origen, paso, cfg)
        borde = int(0.004 * t.FS)
        posicion, uniones, beat = ini, [ini], (ent - ini) / largo
        beats = 0.0
        for n, dura in enumerate(PATRON):
            beats += dura
            fin = ini + int(round(beats * beat))
            q = fin - posicion
            trozo = cruda[:3, ini: ini + q].copy()
            if n >= COMPLETOS:  # sube el filtro a medida que se acorta
                # Si la canción es casi todo graves, el filtro la dejaría muda: sube solo hasta donde aún se oiga
                nivel = lambda x: 10 * np.log10(float((x.sum(0) ** 2).mean()) + 1e-12)
                lleno, original = nivel(trozo), trozo
                for paso_f in range(n - COMPLETOS, -1, -1):
                    trozo = np.stack([t.sin_graves(c, 80 * 1.35 ** paso_f) for c in original])
                    if lleno - nivel(trozo) <= cfg["reglas"]["salto_intencional_db"]:
                        break
                else:
                    trozo = original
            rampa = np.minimum(1, np.minimum(np.arange(q), np.arange(q)[::-1]) / borde)[None, :, None]
            ya[:3, posicion:fin] = trozo * rampa.astype(np.float32)
            posicion = fin
            uniones.append(fin)
        # La voz de A ya salió: la de B puede oírse sobre el loop antes de caer
        e = t.colocar_b(a, b, i, j, int(a.huella["frag"][i]) + largo, 0, origen, total, m, cfg)
        yb = t.anticipar(a, b, ya, e, ent, m.armonia[i, j], paso, cfg)
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_voz=cruda[3], b_voz=e.cruda[3], a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=min(ini, e.desde), entrada=ent, fin=ent,
                        beat=paso, colocada=e, juntas=(e.desde, ent) if e.beats else None, uniones=uniones, salto_intencional=True,
                        notas=["El volumen baja en el loop y sube al caer B a propósito", *t.nota_anticipo(e), *t.nota_cuerpo(db)])
