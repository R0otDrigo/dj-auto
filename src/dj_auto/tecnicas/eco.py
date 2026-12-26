"""Eco y salida: la última palabra de A se repite y entra B."""

import numpy as np

from dj_auto.tecnicas import base as t


class Eco(t.Tecnica):
    nombre = "eco y salida"
    descripcion = "La última palabra de A se repite cada vez más suave mientras entra B"

    def viable(self, a, b, i, j, largo, cfg):
        return t.hay_anticipo(a, b, i, j, cfg)

    def requisitos(self, a, b, m, largo, reglas):
        return {
            "A sale en medio de una frase cantada": t.salida_limpia(a)[:, None],
            "A no canta justo antes, no hay palabra que repetir": (t.voz_media(a, -2, 0) >= 0.35)[:, None],
            "la voz de B chocaría con el eco": (t.voz_media(b, 0, 4) * 4 <= reglas["voces_juntas_beats"])[None],
            "no hay beats suficientes": t.cabe(a, 16, 8)[:, None] & t.cabe(b, 0, 32)[None],
        }

    def factores(self, a, b, m, largo):
        return {"ritmo": m.ritmo, "armonia": 0.3 + 0.7 * m.armonia, "frase": m.frase, "energia": m.energia,
                "voz": np.minimum(1, 0.4 + t.voz_media(a, -2, 0))[:, None] * (1 - t.voz_media(b, 0, 4))[None]
                * np.where(b["frag"] >= 8, 1.0, 0.5)[None]}  # sin lugar para asomar a B, la entrada suena seca

    def render(self, a, b, i, j, largo, m, cfg):
        from scipy.signal import butter, sosfilt

        total, ini, ent, origen, paso = t.preparar_salida(a, i, 0, cfg)
        cruda = t.tramo_a(a, origen, total)
        suelta = cfg["motor"]["soltar_beats"] if t.beats_anticipo(a, b, i, j, int(a.huella["frag"][i]), m, cfg) else 0
        e = t.colocar_b(a, b, i, j, int(a.huella["frag"][i]), suelta, origen, total, m, cfg)
        ya = cruda * t.cambio(total, ent, False)
        # La palabra es el último beat cantado; cada repetición cae en un beat y pierde brillo
        # A tiene que cantar la última palabra: B solo se asoma en sus silencios
        yb = t.anticipar(a, b, ya, e, ent, m.armonia[i, j], paso, cfg, voz="huecos")
        propio = float(np.mean(np.diff(t.muestras_beats(b.huella)[int(b.huella["frag"][j]):][:9])))
        paso_b = paso if e.beats else propio  # con anticipo, B entra al tempo de A
        n = int(paso)
        palabra = cruda[t.VOZ, ent - n: ent].copy()
        borde = np.minimum(1, np.minimum(np.arange(n), np.arange(n)[::-1]) / (0.01 * t.FS))[:, None]
        palabra *= borde.astype(np.float32)
        for k in range(1, 5):
            corte = 6000 / 1.5 ** k
            y = sosfilt(butter(2, corte, "lowpass", fs=t.FS, output="sos"), palabra, axis=0) * 0.62 ** k
            y = y * np.array([1.0, 0.6] if k % 2 else [0.6, 1.0])
            p = ent + int(round((k - 1) * paso_b))
            q = min(total, p + n)
            ya[t.VOZ, p:q] += y[: q - p].astype(np.float32)
        fin = t.soltar(ya, cruda, ent, paso, m.armonia[i, j], cfg) if suelta else ent + int(4 * paso_b)
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        return t.Mezcla(a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_voz=cruda[3], b_voz=e.cruda[3], a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=e.desde, entrada=ent,
                        fin=fin, beat=paso, colocada=e, juntas=(e.desde, fin) if e.beats else None, uniones=[ent], notas=t.nota_anticipo(e) + t.nota_cuerpo(db))
