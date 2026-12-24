"""Transición inventada: el motor arma una receta nueva para cada pareja en vez de usar un efecto fijo.

A termina su momento y empieza un puente de varios compases. En cada compás se decide qué capas de cada canción
suenan y con cuánta fuerza. Una búsqueda evolutiva prueba miles de recetas sobre la energía real de las capas,
y solo la mejor se convierte en audio. B cae en su propio momento al terminar el puente.
"""

from __future__ import annotations

import zlib

import numpy as np
from scipy.signal import butter, sosfiltfilt

from dj_auto.motor import aprender
from dj_auto.tecnicas import base as t

NIVELES = np.array([0.0, 0.4, 0.7, 1.0])
COLA = 2                 # compases en que A puede seguir debajo de B
FILTROS = ("ninguno", "sube", "baja")
REMATES = ("ninguno", "redoble", "respiro")
POBLACION, VUELTAS = 500, 45


def energia_capas(h: dict, desde: int, beats: int, extra_db: float = 0.0) -> np.ndarray:
    """Potencia de cada capa por compás (compases, 4). Fuera de la canción es silencio."""
    k = desde + np.arange(beats)
    dentro = (k >= 0) & (k < len(h["db"]))
    p = np.where(dentro[:, None], 10 ** ((h["db"][np.clip(k, 0, len(h["db"]) - 1)] + extra_db) / 10), 0)
    p = p * np.array([1.0, 0.45, 1.0, 1.0])  # el oído nota menos los graves
    return p.reshape(-1, 4, 4).mean(1)


class Buscador:
    """Busca la mejor receta. Población de recetas = volúmenes de batería y melodía de A y B por compás + compás del bajo."""

    def __init__(self, pa, pb, antes: float, despues: float, ritmo: float, armonia: float, azar, buenas=(), malas=()):
        self.pa, self.pb, self.azar = pa, pb, azar
        self.puente = len(pa) - COLA
        self.ritmo, self.armonia = ritmo, armonia
        db = lambda x: 10 * np.log10(x + 1e-9)
        self.meta = np.concatenate([np.linspace(db(antes), db(despues), self.puente + 1)[1:], np.full(COLA, db(despues))])
        # Cada transición nace con gustos algo distintos: por eso no salen todas iguales
        self.pesos = aprender.heredar_pesos(buenas, np.array([0.5, 0.5, 2.0, 4.0, 2.0, 1.6, 0.5, 1.2, 1.0]), azar)
        self.gusto = dict(zip(("energia", "salto", "ritmo", "choque", "doble", "juntas", "cambios", "vaiven", "plana"), self.pesos))
        n = self.puente + COLA
        # Pocos padres por vez: así dos transiciones seguidas no salen de la misma familia
        elige = lambda rs, k: [rs[i] for i in azar.permutation(len(rs))[:k]]
        self.padres = [(aprender.al_largo(r["capas"], n), round(r["bajo"] * self.puente / max(1, len(r["capas"][0]) - COLA))) for r in elige(buenas, 3)]
        self.evitar = np.array([aprender.al_largo(r["capas"], n) for r in elige(malas, 6)]).reshape(-1, 4, n)

    def fijar(self, v: np.ndarray, bajo: np.ndarray) -> None:
        """Lo que no se negocia: B completa después de la entrada y A apagada al final."""
        v[:, 2:, self.puente:] = 3
        v[:, 0, self.puente:] = np.minimum(v[:, 0, self.puente:], 1)
        v[:, 1, self.puente:] = np.minimum(v[:, 1, self.puente:], 2 if self.armonia > 0.6 else 1)
        v[:, :2, -1] = 0
        np.clip(bajo, 0, self.puente, out=bajo)

    def nota(self, v: np.ndarray, bajo: np.ndarray) -> np.ndarray:
        g, w, n = NIVELES[v] ** 2, self.gusto, v.shape[2]
        de_a = np.arange(n)[None] < bajo[:, None]
        a = np.stack([g[:, 0] * self.pa[:, 0], de_a * self.pa[:, 1], g[:, 1] * self.pa[:, 2]])
        b = np.stack([g[:, 2] * self.pb[:, 0], ~de_a * self.pb[:, 1], g[:, 3] * self.pb[:, 2],
                      np.broadcast_to((np.arange(n) >= self.puente // 2) * self.pb[:, 3], de_a.shape)])
        total = a.sum(0) + b.sum(0) + 1e-9
        db = 10 * np.log10(total)
        fuera = np.maximum(0, np.abs(db - self.meta) - 1.5).mean(1)
        previo = np.concatenate([np.full((len(db), 1), self.meta[0]), db], 1)
        salto = np.maximum(0, np.abs(np.diff(previo, axis=1)) - 2.0).mean(1)
        golpe = np.maximum(a[0], b[0]) / max(self.pa[:, 0].max(), self.pb[:, 0].max(), 1e-9)
        sin_ritmo = np.maximum(0, 0.3 - golpe).mean(1) / 0.3
        choque = (np.minimum(a[2], b[2]) / total).mean(1) * (1.2 - self.armonia)
        doble = (NIVELES[v[:, 0]] * NIVELES[v[:, 2]]).mean(1) * (1.1 - self.ritmo)
        # Lo que el usuario pide: capas de una canción debajo de la otra
        parte = a.sum(0) / total
        juntas = np.minimum(1, np.minimum(parte, 1 - parte) / 0.25)[:, : self.puente].mean(1)
        dif = np.abs(np.diff(v.astype(int), axis=2)) > 0
        cambios = dif.sum(1) + (np.arange(1, n)[None] == bajo[:, None])
        muchos = np.maximum(0, cambios - 2).mean(1)
        # Un puente que no cambia aburre: se espera algo nuevo cada 2 compases, más o menos
        esperados = max(2, self.puente // 2 - 1)
        plana = np.maximum(0, 1 - (cambios[:, : self.puente - 1] > 0).sum(1) / esperados)
        d = np.diff(NIVELES[v], axis=2)
        vaiven = np.maximum(0, d[:, :2]).sum((1, 2)) + np.maximum(0, -d[:, 2:]).sum((1, 2))
        return (w["juntas"] * juntas - w["energia"] * fuera - w["salto"] * salto - w["ritmo"] * sin_ritmo - w["choque"] * choque
                - w["doble"] * doble - w["cambios"] * muchos - w["vaiven"] * vaiven - w["plana"] * plana + self.parentesco(v))

    def parentesco(self, v: np.ndarray) -> np.ndarray:
        """Premia parecerse a una receta que gustó y castiga parecerse a una que no. Copiar igual no da más puntos."""
        r = np.zeros(len(v))
        cerca = lambda u: 1 - np.abs(v[:, :, : self.puente] - u[None, :, : self.puente]).mean((1, 2)) / 3
        if self.padres:
            r += 0.6 * np.minimum(0.85, np.max([cerca(u) for u, _ in self.padres], 0))
        if len(self.evitar):
            r -= 0.6 * np.maximum(0, np.max([cerca(u) for u in self.evitar], 0) - 0.6)
        return r

    def buscar(self) -> tuple[np.ndarray, int, float]:
        z, n = self.azar, self.puente + COLA
        v = z.integers(0, 4, (POBLACION, 4, n))
        v[:, :2] = -np.sort(-v[:, :2], 2)   # punto de partida: A baja y B sube
        v[:, 2:] = np.sort(v[:, 2:], 2)
        bajo = z.integers(0, self.puente + 1, POBLACION)
        for i, (u, b) in enumerate(self.padres * 10):   # los padres entran en la primera generación
            v[i], bajo[i] = u, b
        self.fijar(v, bajo)
        for _ in range(VUELTAS):
            orden = np.argsort(-self.nota(v, bajo))[: POBLACION // 5]
            padre, madre = z.choice(orden, POBLACION), z.choice(orden, POBLACION)
            capa = z.random((POBLACION, 4, 1)) < 0.5
            hijo, hb = np.where(capa, v[padre], v[madre]), np.where(z.random(POBLACION) < 0.5, bajo[padre], bajo[madre])
            # Cambia un tramo seguido de una capa
            i, j = np.sort(z.integers(0, n + 1, (2, POBLACION)), 0)
            tramo = (np.arange(n)[None] >= i[:, None]) & (np.arange(n)[None] < j[:, None])
            toca = (np.arange(4)[None] == z.integers(0, 4, POBLACION)[:, None])[:, :, None] & tramo[:, None]
            hijo = np.where(toca, z.integers(0, 4, POBLACION)[:, None, None], hijo)
            hb = np.where(z.random(POBLACION) < 0.15, z.integers(0, self.puente + 1, POBLACION), hb)
            quedan = POBLACION // 10
            hijo[:quedan], hb[:quedan] = v[orden[:quedan]], bajo[orden[:quedan]]
            v, bajo = hijo, hb
            self.fijar(v, bajo)
        p = self.nota(v, bajo)
        k = int(p.argmax())
        return v[k], int(bajo[k]), float(p[k])


def barrido(x: np.ndarray, desde: int, hasta: int, modo: str, fin: int | None = None) -> np.ndarray:
    """Filtro que se mueve: cruza versiones con cortes cada vez más extremos. `fin`: donde la capa ya calló; después no se filtra."""
    if modo == "ninguno" or hasta <= desde:
        return x
    cortes = (150, 350, 800, 1600) if modo == "sube" else (9000, 4000, 1800, 800)
    tipo = "highpass" if modo == "sube" else "lowpass"
    n, borde = len(cortes), t.FS // 2
    p, q = max(0, desde), min(len(x), fin or len(x))
    i, salida = max(0, p - borde), x.copy()
    trozo = x[i: q + borde]
    lugar = np.clip((np.arange(p, q) - desde) / (hasta - desde), 0, 1) * n
    y = x[p:q] * np.clip(1 - lugar, 0, 1)[:, None]
    for k, corte in enumerate(cortes, 1):
        # Cada filtro solo se oye en su parte del camino
        toca = np.flatnonzero(np.abs(lugar - k) < 1)
        if len(toca):
            u, v = int(toca[0]), int(toca[-1]) + 1
            r, s = max(0, p + u - i - borde), p + v - i + borde
            f = sosfiltfilt(butter(2, corte, tipo, fs=t.FS, output="sos"), trozo[r:s], axis=0)
            w = p + u - i - r
            y[u:v] += f[w: w + v - u] * np.clip(1 - np.abs(lugar[u:v] - k), 0, 1)[:, None]
    salida[p:q] = y
    return salida


def nivelar(ya: np.ndarray, yb: np.ndarray, marcas: np.ndarray, puente: int, salto: float) -> np.ndarray:
    """Mueve el volumen del puente como lo haría un DJ con el fader: ni se hunde ni explota. Fuera del puente no toca nada."""
    from dj_auto.analisis.volumen import nivel, ponderar

    y = ponderar(ya.sum(0) + yb.sum(0), t.FS) ** 2
    compas = int(np.median(np.diff(marcas)))
    mide = lambda p: nivel(y[max(0, p): p + compas])
    antes, despues = mide(int(marcas[0]) - compas), mide(int(marcas[puente]))
    ideal = np.linspace(antes, despues, puente + 2)[1:-1]
    ahora = np.array([mide(int(p)) for p in marcas[:puente]])
    falta = np.clip(ideal - ahora, -6, 6)
    db = np.sign(falta) * np.maximum(0, np.abs(falta) - 0.4 * salto)  # deja pasar los cambios que no molestan
    centros = [(int(p) + compas // 8, g) for p, g in zip(marcas[:puente], db)]
    puntos = [(int(marcas[0]), 0.0), *centros, (int(marcas[puente]) - compas // 16, db[-1]), (int(marcas[puente]), 0.0)]
    return 10 ** (t.curva(ya.shape[1], puntos) / 20)


def redoble(x: np.ndarray, desde: int, beat: float) -> None:
    """Repite un golpe de batería cada vez más corto durante 4 beats, en el mismo lugar."""
    borde, p, suma = int(0.004 * t.FS), desde, 0.0
    fuente = x[desde: desde + int(beat) + 1].copy()
    for dura in (1, 1, 0.5, 0.5, 0.25, 0.25, 0.25, 0.25):
        suma += dura
        q = min(desde + int(round(suma * beat)), len(x))
        n = min(q - p, len(fuente))
        rampa = np.minimum(1, np.minimum(np.arange(n), np.arange(n)[::-1]) / borde)[:, None]
        x[p: p + n] = fuente[:n] * rampa
        p = q


def contar(v: np.ndarray, bajo: int, puente: int) -> str:
    """La receta en palabras."""
    lineas = []
    for c in range(puente):
        suena = [f"{n} de {q}" for k, (n, q) in enumerate((("batería", "A"), ("melodía", "A"), ("batería", "B"), ("melodía", "B"))) if v[k, c] > 0]
        texto = " + ".join(suena + [f"bajo de {'A' if c < bajo else 'B'}"])
        if lineas and lineas[-1][2] == texto:
            lineas[-1][1] = c + 1
        else:
            lineas.append([c + 1, c + 1, texto])
    return "; ".join(f"compás {a}{f'-{b}' if b > a else ''}: {x}" for a, b, x in lineas)


def falta_frase(h: dict) -> np.ndarray:
    """Por fragmento: beats que le faltan a la frase que A está cantando en ese momento. 0 si no canta."""
    x, f = h["tiempos"][h["frag"]], h["frases"]
    if len(f) == 0:
        return np.zeros(len(x))
    dentro = (f[None, :, 0] + 0.06 < x[:, None]) & (x[:, None] < f[None, :, 1] - 0.06)
    return np.where(dentro, f[None, :, 1] - x[:, None], 0).max(1) * h["bpm"] / 60


def encuentro(tempo: np.ndarray, solo_b: float) -> np.ndarray:
    """Cuánto cambia el tempo de A para encontrarse con B. `tempo` = bpm de A / bpm de B - 1.

    Con poca diferencia solo se mueve B. Con más, cada canción pone la mitad: así ninguna suena forzada.
    """
    return np.where(np.abs(tempo) <= solo_b, 1.0, (1 + tempo) ** -0.5)


def cambio_real(origen: np.ndarray, destino: np.ndarray) -> float:
    """Mayor cambio de velocidad en 8 beats seguidos. 0,08 = 8 %."""
    n = min(8, len(origen) - 1)
    return float(np.abs((origen[n:] - origen[:-n]) / (destino[n:] - destino[:-n]) - 1).max())


def camino(a, k: int, largo: int, factor: float, cfg: dict):
    """Beats de A desde antes del puente y dónde caen al cambiar de tempo poco a poco."""
    antes, rampa = min(k, cfg["motor"]["antes_beats"]), min(k, cfg["motor"]["acercar_beats"])
    orig = t.muestras_beats(a.huella)[k - antes: k + largo + 4 * COLA + 2]
    n = np.arange(len(orig) - 1) - (antes - rampa)
    # El tempo se mueve de forma pareja al oído: en escala de proporción, no de bpm
    pasos = np.diff(orig) / factor ** np.clip((n + 1) / rampa, 0, 1)
    return antes, rampa, orig, np.concatenate([[0.0], np.cumsum(pasos)])


def tempo_comun(a, b, k: int, kb: int, cfg: dict) -> float:
    """Cuánto cambia A para encontrarse con B, con el tempo de cada una en ese lugar."""
    bpm = lambda h, q: 60 / float(np.mean(np.diff(h["tiempos"][max(0, q - 8): q + 9])))
    return float(encuentro(np.float64(bpm(a.huella, k) / bpm(b.huella, kb) - 1), cfg["motor"]["solo_b"]))


def acercar(a, k: int, largo: int, factor: float, cfg: dict):
    """A cambia de tempo poco a poco antes del puente. Devuelve sus capas, la muestra de origen y dónde cae cada beat."""
    from dj_auto.motor.estirar import deformar

    antes, rampa, orig, destino = camino(a, k, largo, factor, cfg)
    total = int(destino[antes + largo] + cfg["motor"]["despues_beats"] * (destino[-1] - destino[-2]))
    corte = max(0, int(orig[0]) - t.FS)
    x = a.capas[:, corte: int(orig[-1]) + 2 * t.FS].transpose(0, 2, 1).reshape(8, -1)
    y = deformar(x, orig - corte, destino, cfg["motor"]["error_segmento_ms"], corte=antes - rampa)
    capas = np.zeros((8, total), np.float32)
    capas[:, : min(total, y.shape[1])] = y[:, :total]
    return capas.reshape(4, 2, total).transpose(0, 2, 1), orig, destino, antes


class Inventada(t.Tecnica):
    nombre = "inventada"
    descripcion = "El motor arma en el momento un puente propio con capas de las dos canciones"
    largos = (16, 32)
    mezcla_larga = True

    def requisitos(self, a, b, m, largo, reglas):
        u, k = b["unos"], b["frag"][:, None] - np.arange(0, largo + 1, 4)
        regular_b = u[np.maximum(k, 0)].all(1) & (k[:, -1] >= 0)
        return {
            # Cada canción se estira como mucho lo que manda la regla, pero ahora pueden acercarse las dos
            "tempo demasiado distinto": np.abs(np.log1p(m.tempo)) <= 2 * np.log1p(reglas["tempo_max"]),
            # A puede terminar su frase sobre el puente: la voz de B espera hasta la mitad
            "la frase de A no cabe en el puente": (t.salida_posible(a) | (falta_frase(a) <= largo / 2 - 1))[:, None],
            "no hay beats suficientes": t.cabe(a, 16, largo + 4 * COLA)[:, None] & t.cabe(b, largo, 40)[None],
            "la cuenta del compás se rompe": t.compas_regular(a, largo + 4 * COLA)[:, None] & regular_b[None],
        }

    def factores(self, a, b, m, largo):
        entrada = np.where(t.salida_limpia(b), 1.0, 0.4)[None]
        puente = 1 - 0.5 * t.voz_media(a, 0, largo)  # mejor si A deja de cantar sola
        # Si las dos se acercan, la diferencia que se nota es la mitad
        ritmo = m.ritmo + 0.4 * (np.exp(-((m.tempo / 2 / 0.05) ** 2)) - np.exp(-((m.tempo / 0.05) ** 2)))
        return {"ritmo": ritmo, "armonia": m.armonia, "frase": m.frase, "energia": m.energia,
                "voz": 0.5 * entrada + 0.5 * puente[:, None]}

    def viable(self, a, b, i, j, largo, cfg):
        k, kb, tope = int(a.huella["frag"][i]), int(b.huella["frag"][j]), cfg["reglas"]["tempo_max"]
        factor = tempo_comun(a, b, k, kb, cfg)
        antes, _, orig, destino = camino(a, k, largo, factor, cfg) if factor != 1 else (0, 0, x := t.muestras_beats(a.huella)[k: k + largo + 1], x)
        de_b = t.muestras_beats(b.huella)[kb - largo: kb + 1]
        # La misma cuenta que se vuelve a hacer con el audio listo
        return (max(cambio_real(orig[: antes + largo + 1], destino[: antes + largo + 1]), cambio_real(de_b, destino[antes: antes + largo + 1])) <= tope)

    def render(self, a, b, i, j, largo, m, cfg):
        cfg = cfg | {"motor": cfg["motor"] | {"anticipo_beats": largo}}
        k, kb = int(a.huella["frag"][i]), int(b.huella["frag"][j])
        factor = tempo_comun(a, b, k, kb, cfg)
        if factor == 1:
            total, ini, ent, origen, paso = t.preparar_salida(a, i, largo, cfg)
            cruda = t.tramo_a(a, origen, total)
            rejilla = t.muestras_beats(a.huella)[k: k + largo + 4 * COLA + 1] - origen
            en_salida = lambda s: s * t.FS - origen
            estira_a = 0.0
        else:
            cruda, orig, destino, antes_n = acercar(a, k, largo, factor, cfg)
            total, rejilla = cruda.shape[1], destino[antes_n: antes_n + largo + 4 * COLA + 1]
            ini, ent, paso = int(round(rejilla[0])), int(round(rejilla[largo])), float(np.mean(np.diff(rejilla)))
            en_salida = lambda s: np.interp(s * t.FS, orig, destino)
            estira_a = cambio_real(orig[: antes_n + largo + 1], destino[: antes_n + largo + 1])
        marcas = np.round(rejilla[::4]).astype(int)
        e = t.colocar_b(a, b, i, j, k + largo, 4 * COLA, 0, total, m, cfg, rejilla)
        estirado = max(estira_a, cambio_real(e.origen[: largo + 1], e.destino[: largo + 1]))

        azar = np.random.default_rng(zlib.crc32(f"{a.id}{b.id}{i}-{j}-{largo}".encode()))
        igual = 20 * np.log10(t.igualar(a, b))
        beats, puente = largo + 4 * COLA, largo // 4
        pa, pb = energia_capas(a.huella, k, beats), energia_capas(b.huella, kb - largo, beats, igual)
        antes = float(energia_capas(a.huella, k - 16, 16).sum(1).mean())
        despues = float(energia_capas(b.huella, kb, 16, igual).sum(1).mean())
        buenas, malas = aprender.familia(cfg)
        busca = Buscador(pa, pb, antes, despues, float(m.ritmo[i, j]), float(m.armonia[i, j]), azar, buenas, malas)
        v, bajo, nota = busca.buscar()
        filtro = aprender.sortear(FILTROS, "filtro", (0.4, 0.35, 0.25), buenas, malas, azar)
        remate = aprender.sortear(REMATES, "remate", (0.4, 0.35, 0.25), buenas, malas, azar)

        def volumen(fila, inicial, suave):
            """Une los niveles de cada compás: con rampa de 2 beats la melodía y de golpe la batería."""
            puntos, ahora = [(0, inicial)], inicial
            for c, nivel in enumerate(NIVELES[fila]):
                if nivel != ahora:
                    dura = int(2 * paso) if suave else int(0.01 * t.FS)
                    # Antes del puente A no se toca: el primer cambio empieza en la marca, no antes
                    p = marcas[c] if c == 0 else marcas[c] - dura
                    puntos += [(p, ahora), (p + dura, nivel)]
                    ahora = nivel
            # Dos rampas seguidas podrían pisarse: se ordenan
            x = np.maximum.accumulate([p for p, _ in puntos])
            return np.interp(np.arange(total), x, [q for _, q in puntos]).astype(np.float32)[:, None]

        cambio_bajo = int(marcas[bajo])
        tiene_a, tiene_b = t.cambio(total, cambio_bajo, False), t.cambio(total, cambio_bajo, True)
        ya, yb = cruda.copy(), e.cruda.copy()
        # Fuera de aquí la canción no suena: no hace falta filtrarla
        desde_b, fin_a = min(ini, e.desde), int(marcas[-1])
        # Los golpes graves van con la canción que lleva el bajo
        for y, si, no, fila, inicial in ((ya, tiene_a, tiene_b, v[0], 1.0), (yb, tiene_b, tiene_a, v[2], 0.0)):
            y[t.BATERIA] = t.ceder_graves(y[t.BATERIA], si, no, desde_b if y is yb else 0, fin_a if y is ya else total) * volumen(fila, inicial, False)
        ya[t.BAJO] *= tiene_a
        yb[t.BAJO] *= tiene_b
        ya[t.MELODIA] = barrido(ya[t.MELODIA], ini, ent, filtro, fin_a) * volumen(v[1], 1.0, True)
        sube = volumen(v[3], 0.0, True)
        limpia = t.cambio(total, ent, True, int(paso))
        yb[t.MELODIA] = t.ceder_graves(yb[t.MELODIA], limpia, 1 - limpia, desde_b, total, 200) * sube
        termina = 0.0 if t.salida_posible(a.huella)[i] else float(falta_frase(a.huella)[i])
        calla_a = int(ini + termina * paso + 0.05 * t.FS) if termina else ini
        ya[t.VOZ] *= t.cambio(total, calla_a, False, int(0.04 * t.FS) if termina else int(0.008 * t.FS))
        if not termina:
            aqui = a.huella["tiempos"][k]
            for p, q in a.huella["frases"]:   # la frase que A empezó justo antes no llega a sonar
                if p + 0.06 < aqui < q - 0.06:
                    ya[t.VOZ] *= t.cambio(total, int(en_salida(p)), False, int(0.03 * t.FS))
        # La voz de B entra con una frase suya desde la mitad del puente
        desde = max(e.desde, int(marcas[puente // 2]))
        _, entra, e.canta = t.relevo(a, b, ya[t.VOZ], e.cruda[t.VOZ], desde, ent, paso, cfg)
        yb[t.VOZ] *= entra

        ultimo = int(marcas[puente - 1])
        if v[0, puente - 1] == 0 and v[2, puente - 1] == 0:
            remate = "ninguno"  # ya no hay batería que repetir ni que callar
        if remate == "redoble":
            redoble((ya if v[0, puente - 1] >= v[2, puente - 1] else yb)[t.BATERIA], ultimo, (ent - ultimo) / 4)
        elif remate == "respiro":
            calla = t.curva(total, [(ent - 2 * paso - 400, 1), (ent - 2 * paso, 0), (ent - 400, 0), (ent, 1)])
            ya[t.BATERIA] *= calla
            yb[t.BATERIA] *= calla
        db = t.dar_cuerpo(yb, cruda, ent, paso, cfg)
        fader = nivelar(ya, yb, marcas, puente, cfg["reglas"]["salto_db"])
        ya *= fader
        yb *= fader
        extras = [x for x in (f"filtro que {filtro} en la melodía de A" if filtro != "ninguno" else "",
                              {"redoble": "redoble de batería antes de caer B", "respiro": "la batería calla 2 beats antes de caer B"}.get(remate, "")) if x]
        if factor != 1:
            extras.append(f"A {'acelera' if factor > 1 else 'baja'} {abs(factor - 1) * 100:.0f} % poco a poco para encontrarse con B")
        if termina:
            extras.append(f"A termina de cantar su frase {termina:.0f} beats dentro del puente")
        return t.Mezcla(
            a=ya, b=yb, a_cruda=cruda[:3].sum(0), b_cruda=e.cruda[:3].sum(0), a_golpes=cruda[0], b_golpes=e.cruda[0], inicio=ini, entrada=ent, fin=int(marcas[-1]), beat=paso,
            colocada=e, estirado=estirado, juntas=(max(ini, e.desde), int(marcas[-1])), uniones=sorted({ini, cambio_bajo, ent, ultimo}),
            notas=["Receta: " + contar(v, bajo, puente), *extras, *t.nota_anticipo(e), *t.nota_cuerpo(db)],
            receta={"capas": v.tolist(), "bajo": bajo, "filtro": filtro, "remate": remate, "nota": round(nota, 3), "pesos": [round(float(x), 3) for x in busca.pesos]})
