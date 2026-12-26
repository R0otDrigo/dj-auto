"""Misma palabra: A termina en una palabra y B entra cantando esa misma."""

import numpy as np

from dj_auto.huella import palabras
from dj_auto.tecnicas import base as t


class MismaPalabra(t.Tecnica):
    nombre = "misma palabra"
    descripcion = "A termina en una palabra, su eco se repite a tiempo y B entra cantando la misma"

    def viable(self, a, b, i, j, largo, cfg):
        return t.hay_anticipo(a, b, i, j, cfg)   # igual que el corte: sin oír antes a B se siente brusco

    def requisitos(self, a, b, m, largo, reglas):
        return {
            "no comparten una palabra en esa unión": palabras.matriz(a, b) > 0,
            "tempo demasiado distinto": np.abs(m.tempo) <= reglas["tempo_max"],
            "no hay beats suficientes": t.cabe(a, 16, 8)[:, None] & t.cabe(b, 8, 32)[None],   # 8 antes, para que B se asome
        }

    def factores(self, a, b, m, largo):
        return {"ritmo": m.ritmo, "armonia": 0.4 + 0.6 * m.armonia, "frase": m.frase,
                "energia": m.energia, "voz": 0.4 + 0.6 * palabras.matriz(a, b)}

    def render(self, a, b, i, j, largo, m, cfg):
        total, _, ent, origen, paso = t.preparar_salida(a, i, 0, cfg)
        ha, k = a.huella, int(a.huella["frag"][i])
        cruda = t.tramo_a(a, origen, total)
        n = cfg["motor"]["soltar_beats"] if t.beats_anticipo(a, b, i, j, k, m, cfg) else 0
        e = t.colocar_b(a, b, i, j, k, n, origen, total, m, cfg)
        ya = cruda * t.cambio(total, ent, False)

        _, ia, _, abre = palabras.cruces(ha, b.huella)[i, j]
        beats = np.arange(len(ha["tiempos"]))
        p, q = (int(np.interp(x, beats, ha["tiempos"]) * t.FS - origen) for x in ha["palabras"]["beat"][ia])
        margen = int(0.04 * t.FS)
        # B canta desde la unión, o desde un poco antes si su frase arranca antes del uno
        entra, hb = ent, b.huella
        if abre:
            muestra = np.interp(int(hb["frag"][j]) + abre, np.arange(len(hb["tiempos"])), t.muestras_beats(hb))
            entra = min(ent, int(np.interp(muestra, e.origen, e.destino)) - margen)
        p, q = max(0, p - margen), min(entra, q + 2 * margen)
        ya[t.VOZ] *= t.cambio(total, q, False)   # después de la palabra, A ya no canta
        ecos = self._ecos(ya, cruda[t.VOZ, p:q], p, entra, paso, cfg)
        # La voz de B se guarda hasta entonces: así la palabra repetida se nota
        yb = t.anticipar(a, b, ya, e, ent, m.armonia[i, j], paso, cfg, voz="nada")
        yb[t.VOZ] = e.cruda[t.VOZ] * t.cambio(total, entra, True)
        fin = t.soltar(ya, cruda, ent, paso, m.armonia[i, j], cfg) if n else ent
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        return t.Mezcla(
            a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_voz=cruda[3], b_voz=e.cruda[3], a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=e.desde, entrada=ent, fin=fin,
            beat=paso, colocada=e, juntas=(e.desde, fin) if e.beats else None, uniones=[ent],
            notas=[f"Las dos cantan «{ha['palabras']['raiz'][ia]}»" + (f"; la de A se repite {ecos} {'vez' if ecos == 1 else 'veces'}" if ecos else ""),
                   *t.nota_anticipo(e), *t.nota_cuerpo(db)])

    @staticmethod
    def _ecos(ya: np.ndarray, palabra: np.ndarray, p: int, hasta: int, beat: float, cfg: dict) -> int:
        """Repite la palabra de A cada tantos beats enteros como dure, más suave cada vez, sin pasar de la unión."""
        largo = len(palabra)
        if largo < int(0.08 * t.FS):
            return 0
        cada = int(np.ceil(largo / beat - 0.1)) * beat
        borde = np.minimum(1, np.minimum(np.arange(largo), np.arange(largo)[::-1]) / (0.015 * t.FS))[:, None].astype(np.float32)
        suave, n = t.sin_graves(palabra, 250) * borde, 0
        while n < cfg["motor"]["palabra_ecos"] and p + int((n + 1) * cada) + largo <= hasta:
            n += 1
            x = p + int(n * cada)
            ya[t.VOZ, x: x + largo] += suave * cfg["motor"]["palabra_eco_baja"] ** n
        return n
