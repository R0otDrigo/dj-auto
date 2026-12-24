"""Puente con eco: une canciones de tempo muy distinto sin cortar en seco.

Los dos ritmos no pueden sonar juntos, así que A termina su frase y su último golpe queda repitiéndose al tempo de B.
Debajo ya suena B, a la mitad de su fuerza y sin tapar el eco, que sube hasta caer completa en su momento.
"""

import numpy as np

from dj_auto.tecnicas import base as t


class PuenteEco(t.Tecnica):
    nombre = "puente con eco"
    descripcion = "A termina, su eco se queda sonando y B crece por debajo hasta caer completa"
    largos = (8, 16)

    def requisitos(self, a, b, m, largo, reglas):
        u, k = b["unos"], b["frag"][:, None] - np.arange(0, largo + 1, 4)
        return {
            # Hasta dos veces el límite, las dos canciones pueden acercarse poniendo la mitad cada una
            "el tempo es parecido: hay formas mejores": np.abs(np.log1p(m.tempo)) > 2 * np.log1p(reglas["tempo_max"]),
            "A sale en medio de una frase cantada": t.salida_posible(a)[:, None],
            "no hay beats suficientes": t.cabe(a, 16, 8)[:, None] & t.cabe(b, largo, 32)[None],
            "la cuenta del compás se rompe": (u[np.maximum(k, 0)].all(1) & (k[:, -1] >= 0))[None],
        }

    def factores(self, a, b, m, largo):
        # El tempo ya no importa; sí que B tenga con qué llenar el puente
        lleno = np.clip((t.voz_media(b, -largo, 0) + 0.4), 0, 1)
        entrada = np.where(t.salida_limpia(b), 1.0, 0.5)
        return {"ritmo": np.full(m.ritmo.shape, 0.45), "armonia": 0.4 + 0.6 * m.armonia, "frase": m.frase, "energia": m.energia,
                "voz": np.broadcast_to((0.5 * lleno + 0.5 * entrada)[None], m.ritmo.shape)}

    def render(self, a, b, i, j, largo, m, cfg):
        ha, kb = a.huella, int(b.huella["frag"][j])
        beats_a, beats_b = t.muestras_beats(ha), t.muestras_beats(b.huella)
        k = int(ha["frag"][i])
        origen = beats_a[max(0, k - cfg["motor"]["antes_beats"])]
        ini = int(round(beats_a[k] - origen))
        rejilla = ini + beats_b[kb - largo: kb + 1] - beats_b[kb - largo]   # B a su propio tempo desde el primer beat
        ent, paso = int(round(rejilla[-1])), float(np.mean(np.diff(rejilla)))
        total = ent + int(cfg["motor"]["despues_beats"] * paso)
        cruda = t.tramo_a(a, origen, total)
        e = t.colocar_b(a, b, i, j, k, 0, origen, total, m, cfg, rejilla)

        ya = cruda * t.cambio(total, ini, False)
        t.callar_arranque(a, ya, ini, origen, float(np.median(np.diff(beats_a))), cfg)
        # El último beat de A se repite sobre los beats de B, cada vez más suave y sin graves
        n = int(round(beats_a[k] - beats_a[k - 1]))
        golpe = ya[:, max(0, ini - n): ini].copy()
        borde = np.minimum(1, np.minimum(np.arange(golpe.shape[1]), np.arange(golpe.shape[1])[::-1]) / (0.008 * t.FS))[None, :, None].astype(np.float32)
        golpe[t.BAJO] = 0
        golpe = np.stack([t.sin_graves(c, 250) for c in golpe]) * borde
        for c in range(min(8, largo)):
            p = int(round(rejilla[c]))
            q = min(total, p + min(golpe.shape[1], int(paso)))
            ya[:, p:q] += golpe[:, : q - p] * 0.6 * 0.72 ** c
        # B crece: su base ya puede sonar porque la de A terminó; así el puente no queda vacío
        yb, sube = e.cruda.copy(), t.curva(total, [(ini - 200, 0.0), (ini, 0.6), (ent, 0.95), (ent + 1, 1.0)])
        yb[:3] *= sube
        yb[t.VOZ] *= t.voz_en_huecos(a, b, ya[t.VOZ], e.cruda[t.VOZ], ini, ent, paso, cfg)
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        fader = t.nivelar(ya, yb, np.round(rejilla[::4]).astype(int), largo // 4, cfg["reglas"]["salto_db"])
        ya *= fader
        yb *= fader
        cambio = a.huella["f_bpm"][i] / b.huella["f_bpm"][j] - 1
        return t.Mezcla(
            a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=ini, entrada=ent, fin=ent,
            beat=paso, ritmo_en=ini, colocada=e, uniones=[ini, ent],
            notas=[f"Tempos muy distintos ({abs(cambio) * 100:.0f} %): el eco de A cubre el cambio mientras B crece", *t.nota_cuerpo(db)])
