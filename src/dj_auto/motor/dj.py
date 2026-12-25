"""DJ continuo: elige canciones que combinan, las mezcla una tras otra y atiende pedidos."""

from __future__ import annotations

import copy
import json
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import Biblioteca, genero, utiles
from dj_auto.huella.cancion import preparar
from dj_auto.huella.ganchos import clase_entrada
from dj_auto.motor import aprender, estilos, guardadas, medir, parejas
from dj_auto.motor.estirar import FS
from dj_auto.motor.matriz import _parecido_tonal
from dj_auto.motor.mezclar import ensayar, explicar, generar, puntuar, repartir, tiempo
from dj_auto.motor.sesion import _simple, ajuste_octava, buscar, carpeta_libre
from dj_auto.tecnicas.base import muestras_beats


def _plano(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn").strip()


@dataclass
class Pedido:
    segundo: float
    texto: str


@dataclass
class Paso:
    """Una transición ya elegida."""

    b: object
    candidata: object
    audio: np.ndarray       # transición completa al volumen de A en la sesión
    origen: int             # muestra de A donde empieza `audio`
    union: int              # muestra de `audio` donde sigue B original
    sigue: int              # muestra de B donde continúa
    espera_s: float


@dataclass
class Estado:
    """Lo que suena ahora. `cursor` y `entro` son de la canción; `reloj` es de la sesión."""

    a: object
    g: float                # volumen de la canción en la sesión
    fichas: list[dict]      # de aquí salen las siguientes canciones
    cursor: int = 0
    entro: float = 0.0      # segundo de la canción en que quedó al frente
    reloj: int = 0
    tipo: str = "inicio"    # cómo entró: decide cuánto suena
    turno: int = 0          # lugar en la ola de energía


@dataclass
class Parte:
    """Un trozo de la sesión, ya decidido y listo para sonar."""

    tipo: str               # "cancion", "transicion" o "final"
    audio: np.ndarray
    cancion: str            # la que suena, o la que entra si es una transición
    genero: str
    segundo: float          # segundo de la sesión en que empieza este trozo
    paso: dict | None = None   # datos de la transición: técnica, medidas, pedido...


class Biblioteca_DJ:
    """Canciones listas, cargadas solo cuando hacen falta."""

    def __init__(self, cfg: dict, perfil):
        self.cfg, self.perfil = cfg, perfil
        self.fichas = utiles(cfg, Biblioteca(carpeta(cfg, "biblioteca")).todas())
        self.separador, self.listas = None, {}

    def generos(self) -> dict[str, list[dict]]:
        g: dict[str, list[dict]] = {}
        for f in self.fichas:
            g.setdefault(genero(f), []).append(f)
        return g

    def pedir(self, texto: str) -> tuple[list[dict], str]:
        """Un género completo o una sola canción. Devuelve las opciones y el género donde se sigue después."""
        for nombre, fichas in self.generos().items():
            if _plano(nombre) == _plano(texto):
                return fichas, nombre
        f = buscar(self.fichas, texto)
        return [f], genero(f)

    def cargar(self, ficha: dict, bpm: float | None = None):
        """`bpm` de la canción que suena: si hace falta, esta se cuenta a la mitad o al doble."""
        ajuste = ajuste_octava({"bpm": bpm}, ficha, self.cfg["reglas"]["tempo_max"]) if bpm else []
        clave = (ficha["id"], json.dumps(ajuste))
        if clave not in self.listas:
            self.listas[clave], self.separador = preparar(self.cfg, ficha, self.perfil, self.separador, ajuste)
        return self.listas[clave]

    def soltar(self, salvo) -> None:
        for c in self.listas.values():
            if c not in salvo:
                c.soltar()

    def aliviar(self, salvo: set[str], cuantas: int) -> None:
        """El audio de una canción ocupa cientos de MB: quedan las de `salvo` y las últimas usadas."""
        cargadas = [c for c in self.listas.values() if "capas" in c.__dict__ and c.id not in salvo]
        for c in sorted(cargadas, key=lambda c: -getattr(c, "usada", 0))[cuantas:]:
            c.soltar()


def cercania(a: dict, ficha: dict, h: dict | None) -> float:
    """Comparación rápida entre canciones, para no estudiar a fondo una biblioteca enorme."""
    if not (a["bpm"] > 0 and ficha["bpm"] > 0):
        return 0.0
    r = np.log2(float(a["bpm"]) / ficha["bpm"])
    r = min(abs(r), abs(r - 1), abs(r + 1))
    # Entre dos lejanas también hay una menos mala: sin esto, pasar de 129 a 114 valía lo mismo que pasar a 98
    lejos = 0.3 * min(1.0, max(0.0, r - 0.06) / 0.34)
    return float(np.exp(-((r / 0.09) ** 2))) - lejos + (0.5 * _parecido_tonal(a["tono"], h["tono"]) if h else 0.25)


def salto_tempo(a: float, b: float) -> float:
    """Cuánto cambia el ritmo que se baila al pasar de un tempo al otro (0.1 = 10 %). El doble o la mitad se bailan igual."""
    if not (a > 0 and b > 0):
        return 0.0
    r = np.log2(b / a)
    return float(2 ** min(abs(r), abs(r - 1), abs(r + 1)) - 1)


def artista(ficha: dict) -> str:
    """De "03 - Artista ft. Otro - Título" saca "artista"."""
    partes = [p for p in Path(ficha.get("ruta", "")).stem.split(" - ") if not p.strip().isdigit()]
    return _plano(re.split(r"\b(?:ft|feat|con)\b|&|,", partes[0], flags=re.I)[0]) if len(partes) > 1 else ""


def _con(cfg: dict, a, desde: float, hasta: float) -> dict:
    """Copia de la configuración que solo permite salir de A entre dos segundos."""
    c = copy.copy(cfg)
    d = float(a.huella["duracion"])
    seguro = {} if cfg["dj"].get("inventar_en_fiesta") else {"experimentar": 0, "pesos": cfg["motor"]["pesos"] | {"curiosidad": 0}}
    c["motor"] = cfg["motor"] | seguro | {"salida_a": [desde / d, min(1.0, hasta / d)], "resto_b_s": cfg["dj"]["resto_b_s"]}
    return c


def en_fase(x: np.ndarray, y: np.ndarray) -> int:
    """Muestra de `y` desde la que la onda sigue mejor a `x`."""
    c = np.correlate(y, x, "valid")
    e = np.sqrt(np.convolve(y ** 2, np.ones(len(x)), "valid") + 1e-9)
    return int(np.argmax(c / e))


def unir(r, cruda_b: np.ndarray, total: int) -> tuple[int, int]:
    """Beat del final donde B ya va sola y a su tempo: (muestra en la transición, muestra en B)."""
    destino, orig = np.round(r.colocada.destino).astype(int), np.round(r.colocada.origen).astype(int)
    k = int(np.flatnonzero(destino <= total - int(0.4 * FS))[-1])
    p, q, n, margen = int(destino[k]), int(orig[k]), int(0.05 * FS), int(0.006 * FS)
    # Ajuste fino: que la onda siga en fase y no se note la costura
    x = r.b.sum(0)[p: p + n].mean(1)
    y = cruda_b[max(0, q - margen): q + n + margen].mean(1)
    if len(y) >= n + 2 * margen and np.abs(x).max() > 1e-4:
        q += en_fase(x, y) - margen
    return p, q


class DJ:
    # En vivo se cambia por una función que recibe las mezclas válidas y dice si hay que dejar de buscar
    interrumpir = staticmethod(lambda validas: False)
    # Y por otra que recibe la muestra de A donde empezaría la mezcla y dice si todavía alcanza el tiempo
    alcanza = staticmethod(lambda origen: True)

    turno, _ruta = 0, (None, [])   # lugar en la ola y última ruta calculada
    _lejos = (None, [])            # la que suena y con quiénes quedó muy fuera de beat (None: una que sí calzaba)
    hacia: list[dict] = []         # canciones pedidas que no cupieron con la que suena
    apartadas: frozenset = frozenset()   # canciones que fallaron al cargar
    sin_pulso: frozenset = frozenset()   # canciones de las que no se puede salir a ritmo: el pulso detectado no es claro
    motivos: Counter = Counter()   # qué reglas se rompen: dice dónde se va el tiempo

    def __init__(self, cfg: dict, perfil, detector, semilla: int = 1, avisar=print):
        self.cfg, self.perfil, self.detector, self.avisar = cfg, perfil, detector, avisar
        self.bib = Biblioteca_DJ(cfg, perfil)
        self.azar = np.random.default_rng(semilla)
        self.historial: list[str] = []
        self.tocadas: list[str] = []
        self.rechazos = 0

    def primera(self, fichas: list[dict]):
        """Empieza con energía media: así queda lugar para subir. Entre las tres más cercanas, al azar.

        No empieza por una de tempo muy distinto a las demás: casi ninguna podría seguirla.
        """
        siguen = np.array([sum(cercania(f, x, None) > 0.75 for x in fichas) for f in fichas])
        fichas = [f for f, n in zip(fichas, siguen) if n >= np.median(siguen)]
        listas = [c for f in fichas if (c := self.probar(f))]
        if not listas:
            raise ValueError("ninguna de esas canciones se pudo preparar")
        ritmo = np.array([np.median(c.huella["f_densidad"]) + 0.02 * c.huella["lufs"] for c in listas])
        orden = np.argsort(np.abs(ritmo - np.median(ritmo)))[:3]
        return listas[int(self.azar.choice(orden))]

    def intensidad(self, c) -> float:
        """Lugar de 0 a 1 entre las canciones ya cargadas: qué tan movida y fuerte es."""
        fuerza = lambda h: float(np.median(h["f_densidad"]) + 0.02 * h["lufs"])
        otras = np.array([fuerza(x.huella) for x in self.bib.listas.values()])
        return float((otras < fuerza(c.huella)).sum() / max(1, len(otras) - 1))

    @staticmethod
    def tipo_entrada(b, c) -> str:
        _, entra = c.tecnica.cruce(c.largo)
        return clase_entrada(b.huella, int(b.huella["frag_compas"][c.j]) + entra // 4)

    def plan(self) -> dict | None:
        d = self.cfg["dj"]
        return d["ritmos"][d["ritmo"]] if d.get("ritmo") else None

    def ola(self, e: Estado) -> tuple[str, float | None]:
        """Entrada e intensidad que tocan ahora: varias suben, una llega al pico y luego se descansa."""
        p, self.turno = self.plan(), e.turno
        return tuple(p["ola"][e.turno % len(p["ola"])]) if p else ("hit", None)

    def probar(self, ficha: dict, bpm: float | None = None):
        """Carga una canción. Si está dañada se aparta el resto de la sesión: una sola no puede dejar sin mezclas a las demás."""
        if ficha["id"] in self.apartadas:
            return None
        try:
            return self.bib.cargar(ficha, bpm)
        except MemoryError:
            raise
        except Exception as x:
            self.apartar(ficha["id"], x)

    def apartar(self, id: str, x: Exception) -> None:
        nombre = next((Path(f.get("ruta", id)).stem for f in self.bib.fichas if f["id"] == id), id)
        self.apartadas = self.apartadas | {id}
        self.avisar(f"  {nombre} no se puede usar: {x}")

    def repetir(self, a, fichas: list[dict], desde: float, hasta: float, g: float) -> Paso | None:
        """Una mezcla guardada que salga de A entre esos segundos hacia una de esas canciones, si no sonó hace poco."""
        hay = [x for x in guardadas.leer(self.cfg) if x["ids"][0] == a.id and not parejas.no_van(self.cfg, *x["ids"])]
        if not hay:
            return None
        recientes = set(self.tocadas[-max(1, len(fichas) // 2):]) | self.apartadas
        por = {f["id"]: f for f in fichas if f["id"] not in recientes}
        hay = [x for x in hay if x["ids"][1] in por and desde <= x["sale_s"] <= hasta]
        for k in self.azar.permutation(len(hay)):
            x = hay[k]
            if not self.alcanza(x["origen"]):
                continue
            b = self.probar(por[x["ids"][1]], float(a.huella["bpm"]))
            if b is None:
                continue
            try:
                paso = guardadas.armar(self.cfg, x, a, b, g)
                b.capas
            except MemoryError:
                raise
            except Exception as e:
                self.avisar(f"  La mezcla guardada {x['a']} → {x['b']} no se pudo usar: {e}")
                continue
            paso.espera_s = x["sale_s"] - desde
            return paso
        return None

    def junta(self, id_a: str, ficha: dict) -> float:
        """Premio para la canción que la persona guardó mezclada con esta."""
        return self.cfg["dj"].get("peso_guardada", 0) * ((id_a, ficha["id"]) in guardadas.juntas(self.cfg))

    def opciones(self, a, fichas: list[dict], vetadas: bool = False) -> list[dict]:
        """Las canciones que mejor siguen a A. Las que la persona dijo que no van con ella quedan fuera, salvo que haya pedido justo esa.

        `vetadas`: también esas. Nada más se dejó mezclar; antes que callar la música, vale cualquiera.
        """
        fichas = [f for f in fichas if f["id"] not in self.apartadas]
        if not vetadas and len(fichas) > 1 and (fuera := parejas.leer(self.cfg)):
            fichas = [f for f in fichas if frozenset((a.id, f["id"])) not in fuera]
        if not any(f["id"] != a.id for f in fichas):
            return []
        quedan = [f for f in fichas if f["id"] not in self.tocadas]
        if not quedan:  # ya sonaron todas: vuelven las más antiguas, nunca la actual
            quedan = [f for f in fichas if f["id"] != a.id]
            quedan.sort(key=lambda f: max(k for k, x in enumerate(self.tocadas) if x == f["id"]))
            quedan = quedan[: max(1, len(quedan) // 2)]
        h = {i: c.huella for (i, _), c in self.bib.listas.items()}
        def nota(f):
            cerca = cercania(a.huella, f, h.get(f["id"])) - self.choque(getattr(a, "genero", ""), f) + self.junta(a.id, f)
            # Un puente tiene que estar cerca de los dos lados: vale lo que valga su lado peor
            return min(cerca, 1.5 * self.acerca(f, h.get(f["id"]))) if self.hacia else cerca
        quedan.sort(key=lambda f: -nota(f))
        return quedan[: self.cfg["dj"]["vecinas"]]

    def choque(self, de: str, ficha: dict) -> float:
        """Cuánto baja una canción si los votos dicen que su género no combina con `de`."""
        peso = self.cfg["dj"].get("peso_estilo", 0)
        return peso * estilos.castigo(self.cfg, de, genero(ficha)) if peso and de and "ruta" in ficha else 0.0

    @staticmethod
    def lejos(a, b, c) -> float:
        """Salto de tempo justo donde se unen."""
        return salto_tempo(float(a.huella["f_bpm"][c.i]), float(b.huella["f_bpm"][c.j]))

    def comodidad(self, a, b, c) -> float:
        """Lo que se sabe antes de armar la mezcla y en los votos separó las buenas de las malas: el salto de tempo. Y lo que la persona pide: fundir en vez de saltar."""
        d = self.cfg["dj"]
        libre, tope = d.get("tempo_comodo", (0.04, 0.16))
        nota = -d.get("castigo_tempo", 0) * float(np.clip((self.lejos(a, b, c) - libre) / (tope - libre), 0, 2))
        return nota + d.get("premio_fundir", 0) * bool(getattr(c.tecnica, "funde", False))

    def acerca(self, ficha: dict, h: dict | None) -> float:
        """Si un pedido no se dejó mezclar, cuánto ayuda esta canción a llegar a él (0 a 1)."""
        if not self.hacia:
            return 0.0
        x, listas = h or {"bpm": ficha["bpm"], "tono": None}, {i: c.huella for (i, _), c in self.bib.listas.items()}
        propio = genero(ficha) if "ruta" in ficha else ""
        fuera = parejas.leer(self.cfg)
        van = [f for f in self.hacia if frozenset((ficha["id"], f["id"])) not in fuera]
        return max([0.0, *(cercania(x, f, listas.get(f["id"]) if h else None) - self.choque(propio, f) for f in van)]) / 1.5

    def ruta(self, e: Estado, cuantas: int | None = None) -> list[dict]:
        """Las próximas canciones previstas. Es un plan, no una promesa: manda la mezcla que de verdad quede bien."""
        return [{"id": f["id"], "nombre": Path(f.get("ruta", f["id"])).stem, "genero": genero(f) if "ruta" in f else ""} for f in self.planear(e.a, e.fichas, e.turno, cuantas)]

    def planear(self, a, fichas: list[dict], turno: int, cuantas: int | None = None) -> list[dict]:
        """Camino de canciones que se llevan bien una con otra, siguen la ola y no repiten artista seguido.

        Mira varios caminos a la vez y se queda con el mejor: así no gasta pronto la única que une dos tempos.
        Solo compara datos ya guardados, por eso sirve igual con 500 canciones.
        """
        cuantas = cuantas or self.cfg["dj"].get("ruta", 6)
        fuera = parejas.leer(self.cfg)
        clave = a.id, len(self.tocadas), turno, cuantas, len(fichas), fichas[0]["id"] if fichas else "", set(fuera)
        if self._ruta[0] == clave:
            return self._ruta[1]
        quedan = [f for f in fichas if f["id"] not in self.tocadas and f["id"] != a.id and f["id"] not in self.apartadas]
        if not quedan:   # ya sonaron todas: vuelven las más antiguas
            self._ruta = clave, self.opciones(a, fichas)[:cuantas]
            return self._ruta[1]
        h = {i: c.huella for (i, _), c in self.bib.listas.items()}
        plan, d = self.plan(), self.cfg["dj"]
        fuerza = {i: float(np.median(x["f_densidad"]) + 0.02 * x["lufs"]) for i, x in h.items()}
        orden = np.sort(list(fuerza.values()))
        puesto = {i: float(np.searchsorted(orden, x) / max(1, len(orden) - 1)) for i, x in fuerza.items()}
        quien = {f["id"]: artista(f) for f in quedan}
        inicio = {"bpm": a.huella["bpm"], "tono": a.huella["tono"], "genero": getattr(a, "genero", ""), "id": a.id}
        propio = next((artista(f) for f in self.bib.fichas if f["id"] == a.id), "")
        # Son miles de comparaciones: lo que sale de los votos y de las guardadas se consulta una sola vez
        genero_de = {f["id"]: genero(f) if "ruta" in f else "" for f in quedan}
        ejemplo = {genero_de[f["id"]]: f for f in quedan}
        choques = {de: {g: self.choque(de, f) for g, f in ejemplo.items()} for de in {inicio["genero"], *ejemplo}}
        premio, juntas = d.get("peso_guardada", 0), guardadas.juntas(self.cfg)
        caminos = [(0.0, [], inicio, [propio])]
        for n in range(min(cuantas, len(quedan))):
            meta = plan["ola"][(turno + n) % len(plan["ola"])][1] if plan else None
            nuevos = []
            for nota, camino, x, artistas in caminos:
                for f in quedan:
                    if any(f is y for y in camino):
                        continue
                    hf = h.get(f["id"]) if x["tono"] is not None else None
                    p = cercania(x, f, hf) - 0.3 * bool(quien[f["id"]] and quien[f["id"]] in artistas[-2:])
                    p += premio * ((x["id"], f["id"]) in juntas) - choques[x["genero"]][genero_de[f["id"]]]
                    p -= 9 * (bool(fuera) and frozenset((x["id"], f["id"])) in fuera)      # al final de todo: solo si no queda otra
                    if meta is not None:
                        p -= 0.4 * abs(puesto.get(f["id"], 0.5) - meta)
                    nuevos.append((nota + p, camino, f, artistas))
            nuevos.sort(key=lambda y: -y[0])
            caminos = [(p, c + [f], {"bpm": f["bpm"], "tono": h[f["id"]]["tono"] if f["id"] in h else None, "genero": genero_de[f["id"]], "id": f["id"]}, s + [quien[f["id"]]])
                       for p, c, f, s in nuevos[:12]]
        self._ruta = clave, caminos[0][1]
        return self._ruta[1]

    def buscar_paso(self, a, fichas: list[dict], desde: float, hasta: float, ganancia: float, pronto: bool, simples: bool = False,
                    cuidar_coro: bool = True, insistir: bool = False, ola: tuple[str, float | None] = ("hit", None), rescate: bool = False, vetadas: bool = False, cerca: bool = False) -> Paso | None:
        """La mejor transición válida desde A entre esos segundos. `simples`: solo técnicas que no superponen los dos ritmos.

        `ola`: cómo conviene que entre B y qué intensidad debería tener.
        `rescate`: la base de A le pasa el turno a la de B, cada una a su tempo. Como los ritmos no suenan juntos, se permite que no calcen.
        `vetadas`: también las canciones que la persona dijo que no van con A.
        `cerca`: solo uniones que no cambian de golpe el ritmo que se baila.
        """
        d, cfg = self.cfg["dj"], _con(self.cfg, a, desde, hasta)
        if rescate:
            cfg["reglas"] = cfg["reglas"] | {"rescate": True}
        cfg["motor"]["entrada"] = ola[0]
        todas = []
        # La ruta solo inclina la balanza en los cambios normales; un pedido manda sobre el plan
        previstas = {} if pronto else {f["id"]: 1 / (1 + n) for n, f in enumerate(self.planear(a, fichas, self.turno))}
        for f in self.opciones(a, fichas, vetadas):
            if self.interrumpir([]):
                return None
            b = self.probar(f, float(a.huella["bpm"]))
            if b is None:
                continue
            cs, _, m = generar(a, b, cfg, cuidar_coro, False)
            if not cs:
                continue
            # B debe tener después una buena salida: que su momento hit quepa entero
            hits = b.huella["hits"]
            futuro = float(hits[:, 2].max()) if len(hits) else 0.0
            if simples:
                cs = [c for c in cs if not c.tecnica.mezcla_larga]
            if rescate:
                cs = [c for c in cs if c.tecnica.nombre == "relevo de bases"]
            if cerca:
                cs = [c for c in cs if self.lejos(a, b, c) <= d.get("tempo_comodo", (0.04, 0.16))[1]]
            fuera = d.get("peso_ola", 0) * abs(self.intensidad(b) - ola[1]) if ola[1] is not None else 0.0
            ayuda = (0.0 if pronto else d.get("peso_hacia", 0) * self.acerca(f, b.huella)) - self.choque(getattr(a, "genero", ""), f)
            for c in repartir(cs, 6):
                c.espera = float(a.huella["tiempos"][a.huella["frag"][c.i]]) - desde
                # Quien pide espera hasta que su canción queda al frente: cuenta también lo que dura el puente
                al_frente = c.espera + c.largo * 60 / float(a.huella["bpm"])
                c.orden = c.previo + d["mirar_adelante"] * futuro - (d.get("peso_espera", 0.35) * al_frente / d["atender_s"] if pronto else 0)
                c.orden -= (0.04 if c.tecnica.nombre == "inventada" else 0.08) * self.historial[-2:].count(c.tecnica.nombre)
                c.orden += ayuda - d.get("castigo_pulso", 0) * (b.id in self.sin_pulso)
                c.orden -= d.get("castigo_lejos", 0) * (c.tecnica.nombre == "relevo de bases" and not pronto)
                c.orden += self.comodidad(a, b, c)
                c.tipo = self.tipo_entrada(b, c)
                c.orden += d.get("peso_entrada", 0) * (c.tipo == ola[0]) - fuera + d.get("peso_ruta", 0) * previstas.get(b.id, 0)
                todas.append((c, b, m))
        todas.sort(key=lambda x: -x[0].orden)
        # Alterna canciones para no gastar los intentos en una que no se deja mezclar
        cola, vistas = [], {}
        for x in todas:
            resta = 0.0
            for clave in (x[1].id, x[0].tecnica.nombre):
                vistas[clave] = vistas.get(clave, -1) + 1
                resta += 0.03 * vistas[clave]
            cola.append((x[0].orden - resta, x))
        cola.sort(key=lambda x: -x[0])
        validas, n, corridas = [], 0, self.corridas
        if self._lejos[0] != a.id:
            self._lejos = a.id, []
        lejos = self._lejos[1]   # se suma entre búsquedas de la misma canción
        dudoso, luego = d.get("pulso_dudoso"), set()
        for nota, (c, b, m) in cola:
            if len(validas) >= (1 if rescate else d["opciones"]) or n >= d["renders_max"] and validas or n >= 2 * d["renders_max"]:
                break
            if self.interrumpir(validas):
                break
            if dudoso and lejos and None not in lejos and lejos.count(b.id) >= -(-dudoso["intentos"] // dudoso["canciones"]) and id(c) not in luego \
                    and any(y.id not in lejos for _, (_, y, _) in cola):
                luego.add(id(c))         # con esta falla siempre por mucho: antes de insistir se prueba con otra, para saber de cuál es el problema
                cola.append((nota, (c, b, m)))
                continue
            clave = a.id, b.id, c.tecnica.nombre
            if corridas.get(clave, 0) >= (5 if insistir else 2):
                continue  # el desvío del beat suele ser propio de la pareja: insistir igual no lo arregla
            k = int(a.huella["frag"][c.i])
            origen = int(round(muestras_beats(a.huella)[max(0, k - cfg["motor"]["antes_beats"])]))
            if not self.alcanza(origen):
                continue
            if b.id in self.apartadas:
                continue
            try:
                b.capas   # se leen del disco ahora
            except MemoryError:
                raise
            except Exception as x:
                self.apartar(b.id, x)
                continue
            n += 1
            b.usada = n + 1e6 * len(self.tocadas)
            if hasattr(self.bib, "aliviar"):
                self.bib.aliviar({a.id, b.id, *(v.b.id for v in validas)}, d.get("en_memoria", 4))
            r = ensayar(c, a, b, m, self.detector, cfg)
            c.medidas.pop("audio")
            if rescate and c.rotas and all("beats separados" in x for x in c.rotas):
                c.medidas["rescate"], c.rotas = c.rotas, []
            lejos.append(b.id if dudoso and not c.medidas["separacion_ms"] <= dudoso["veces"] * cfg["reglas"]["separacion_ms"] else None)
            if c.rotas and dudoso and None not in lejos and len(lejos) >= dudoso["intentos"] and len(set(lejos)) >= dudoso["canciones"]:
                self.sin_pulso = self.sin_pulso | {a.id}   # con todas falla por mucho: seguir buscando no sirve
                self.avisar(f"  {a.nombre}: su pulso no es claro, saldrá con un relevo de bases")
                break
            if c.rotas:
                self.rechazos += 1
                self.motivos = self.motivos + Counter(re.sub(r"[-\d.,\[\] ]+", " ", x).strip() for x in c.rotas)
                corridas[clave] = corridas.get(clave, 0) + any("beats separados" in x for x in c.rotas)
                continue
            c.factores["limpieza"] = medir.limpieza(c.medidas, r, cfg["reglas"])
            c.medidas["receta"] = r.receta
            aprender.ajustar_gusto(cfg, c)
            c.puntaje, c.factores = puntuar(c, self.historial, cfg)
            # Una caída o subida de volumen fuerte se nota aunque la técnica la haga a propósito
            c.orden -= d.get("castigo_volumen", 0) * max(0.0, abs(c.medidas["salto_db"]) - d.get("volumen_comodo_db", 5))
            total = r.a.shape[1]
            p, q = unir(r, b.capas.sum(0), total)
            c.medidas |= {"inicio": r.inicio, "entrada": r.entrada, "fin": r.fin, "notas": r.notas, "receta": r.receta}
            validas.append(Paso(b, c, (r.a.sum(0) + r.b.sum(0)) * ganancia, origen, p, q, c.espera))
        if not validas:
            return None
        puntos = np.array([v.candidata.puntaje + v.candidata.orden - v.candidata.previo for v in validas])
        prob = np.exp((puntos - puntos.max()) / 0.05)
        k = int(self.azar.choice(len(validas), p=prob / prob.sum()))
        validas[k].candidata.motivo = explicar(validas[k].candidata, k, len(validas))
        return validas[k]

    def empezar(self, inicio: str) -> Estado:
        fichas, actual = self.bib.pedir(inicio)
        a = self.primera(fichas) if len(fichas) > 1 else self.bib.cargar(fichas[0])
        self.tocadas.append(a.id)
        self.corridas = {}   # parejas y técnicas que ya se midieron fuera de beat: se recuerda toda la sesión
        return Estado(a, float(10 ** ((self.cfg["motor"]["volumen_lufs"] - a.huella["lufs"]) / 20)), self.bib.generos()[actual])

    def ventana(self, e: Estado, margen: float = 0.0) -> tuple[float, tuple[float, float], float]:
        """Segundos de la canción: desde cuándo se puede salir, entre cuáles conviene y el último posible. `margen`: tiempo para calcular en vivo."""
        d = self.cfg["dj"]
        libre = e.cursor / FS + margen + (self.cfg["motor"]["antes_beats"] + 1) * 60 / float(e.a.huella["bpm"])   # antes de esto aún se cruza lo anterior
        tope = float(e.a.huella["duracion"]) - 12
        p = self.plan()
        menos, mas = p["suena"][e.tipo] if p else (d["minimo_s"], d["maximo_s"])
        # Una canción corta sale antes: siempre queda lugar para buscar una buena salida
        desde = max(libre, min(e.entro + menos, tope - 45) if p else e.entro + menos)
        return libre, (desde, min(tope, desde + mas - menos)), tope

    def paso_pedido(self, e: Estado, fichas: list[dict], desde: float, tope: float, igual: bool = False, probado: bool = False) -> Paso | None:
        """Entra pronto. Si no hay mezcla válida, se busca un poco más lejos antes de rendirse.

        `igual`: la persona ya sabe que no combina y la quiere de todos modos. `probado`: con la que suena ya se buscó y no hubo.
        """
        atender = self.cfg["dj"]["atender_s"]
        lejos = 2.5 * atender
        if probado:
            return self._igual(e, fichas, desde, tope)
        paso = self.repetir(e.a, fichas, desde, min(tope, desde + atender), e.g)
        if paso:
            self.hacia = []
            return paso
        # Si se pidió un género hay de dónde elegir: antes de dar un salto de tempo se busca un poco más lejos
        cercanas = ((atender, False, True, True), (lejos, False, True, True)) if len(fichas) > 1 else ()
        for ancho, simples, cuidar, cerca in (*cercanas, (atender, False, True, False), (lejos, True, True, False), (lejos, False, False, False)):
            if e.a.id in self.sin_pulso:
                paso = self.rescatar(e, [fichas], desde, tope)
            else:
                paso = self.buscar_paso(e.a, fichas, desde, min(tope, desde + ancho), e.g, True, simples, cuidar, cerca=cerca)
            if paso:
                self.hacia = []
                return paso
        if igual:
            return self._igual(e, fichas, desde, tope)
        # La siguiente canción se elige para que sirva de puente hacia lo pedido
        self.hacia = fichas
        return None

    def _igual(self, e: Estado, fichas: list[dict], desde: float, tope: float) -> Paso | None:
        """Lo pedido entra aunque los ritmos no calcen: un ritmo le pasa el turno al otro."""
        cerca = min(tope, desde + 2.5 * self.cfg["dj"]["atender_s"])
        paso = self.rescatar(e, [fichas], desde, cerca) or (self.rescatar(e, [fichas], cerca, tope) if cerca < tope else None)
        self.hacia = [] if paso else fichas
        return paso

    def recomendar(self, e: Estado, pedidas: list[dict], desde: float, tope: float) -> dict | None:
        """Una canción que sí se lleva con la que suena y deja más cerca de lo pedido. Solo compara: todavía no arma la mezcla."""
        fuera, antes = {f["id"] for f in pedidas} | {e.a.id}, self.hacia
        self.hacia = pedidas
        try:
            for f in self.opciones(e.a, [f for f in self.bib.fichas if f["id"] not in fuera])[:4]:
                if self.interrumpir([]):
                    return None
                b = self.probar(f, float(e.a.huella["bpm"]))
                if b is not None and generar(e.a, b, _con(self.cfg, e.a, desde, tope), True, False)[0]:
                    return f
        finally:
            self.hacia = antes
        return None

    def rescatar(self, e: Estado, opciones: list[list[dict]], desde: float, tope: float) -> Paso | None:
        """Nada cumplió: antes que quedarse pegado en una canción, se sale con un relevo de bases. No es una mezcla a ritmo y así se dice."""
        # Las que no van juntas, solo si ni así hubo otra
        for vetadas in (False, True) if any(e.a.id in x for x in parejas.leer(self.cfg)) else (False,):
            for fichas in opciones:
                for cuidar in (True, False):
                    self.corridas = {}
                    paso = None if self.interrumpir([]) else self.buscar_paso(e.a, fichas, desde, tope, e.g, False, cuidar_coro=cuidar, insistir=True, ola=self.ola(e), rescate=True, vetadas=vetadas)
                    if paso:
                        return paso
        return None

    def paso_normal(self, e: Estado, normal: tuple[float, float], tope: float) -> Paso | None:
        # Antes que cortar un coro, se busca más lejos en la canción
        pronto = max(self.ventana(e)[0], e.entro + 0.6 * (normal[0] - e.entro))   # y luego algo antes de lo previsto
        antes = ((min(pronto, normal[0]), normal[1], True),) if self.hacia else ()   # hay alguien esperando
        # Lo que la persona guardó va primero, aunque B sea de otro género: igual que esa vez, si su punto de salida todavía no pasó
        paso = None if self.hacia else self.repetir(e.a, self.bib.fichas, min(pronto, normal[0]), tope, e.g)
        if paso:
            return paso
        luego = (*normal, True), (normal[0], tope, True), (min(pronto, normal[0]), tope, True), (normal[0], tope, False)
        # Igual con el tempo: un salto grande solo si en toda la canción no hubo una salida hacia una cercana
        for desde, hasta, cuidar, cerca in (*((*x, False) for x in antes), *((*x, True) for x in luego[:2]), *((*x, False) for x in luego)):
            if e.a.id in self.sin_pulso:
                break
            paso = self.buscar_paso(e.a, e.fichas, desde, hasta, e.g, False, cuidar_coro=cuidar, ola=self.ola(e), cerca=cerca)
            if paso:
                self.hacia = []
                return paso
        # Último recurso antes de callar la música: sin atajos, y si no, con cualquier canción de la biblioteca
        for opciones in (e.fichas, self.bib.fichas):
            if e.a.id in self.sin_pulso:
                break
            self.corridas = {}
            paso = self.buscar_paso(e.a, opciones, normal[0], tope, e.g, False, cuidar_coro=opciones is e.fichas, insistir=True, ola=self.ola(e))
            if paso:
                self.hacia = []
                return paso
        paso = self.rescatar(e, [e.fichas, self.bib.fichas], normal[0], tope)
        if paso:
            self.hacia = []
        return paso

    def coser(self, e: Estado, paso: Paso) -> tuple[np.ndarray, float, int]:
        """Transición con el final cruzado hacia B original, volumen de B y muestra de B donde sigue."""
        b, cruce = paso.b, int(0.012 * FS)
        gb = e.g * 10 ** (np.clip(e.a.huella["lufs"] - b.huella["lufs"], -9, 9) / 20)
        cruda = b.capas[:, paso.sigue: paso.sigue + cruce].sum(0) * gb
        sube = np.linspace(0, 1, len(cruda), dtype=np.float32)[:, None]
        trozo = paso.audio[: paso.union + len(cruda)].copy()
        trozo[paso.union:] = trozo[paso.union:] * (1 - sube) + cruda * sube
        return trozo, gb, paso.sigue + len(cruda)

    def avanzar(self, e: Estado, paso: Paso, largo: int, gb: float, sigue: int, atendido: Pedido | None) -> dict:
        """Pasa a la canción que entra y devuelve los datos de la transición. `largo`: muestras de la transición cosida."""
        c, a, b = paso.candidata, e.a, paso.b
        t0 = e.reloj + max(0, paso.origen - e.cursor)
        seg = lambda k: round((t0 + c.medidas[k]) / FS, 2)
        datos = {
            "a": a.nombre, "b": b.nombre, "ids": [a.id, b.id], "generos": [getattr(a, "genero", ""), getattr(b, "genero", "")], "tecnica": c.tecnica.nombre, "descripcion": c.tecnica.descripcion, "beats": c.largo,
            "sale_a": tiempo(a, c.i), "entra_b": tiempo(b, c.j), "entrada": c.tipo, "sono_s": round((paso.origen + c.medidas["entrada"]) / FS - e.entro, 1), "puntaje": round(c.puntaje, 3),
            "factores": {k: round(v, 2) for k, v in c.factores.items()}, "motivo": c.motivo,
            "pedido": atendido and {"texto": atendido.texto, "segundo": atendido.segundo,
                                    "espera_s": round(seg("inicio") - atendido.segundo, 1)},
            "en_sesion": [seg("inicio"), seg("entrada"), seg("fin")], "medidas": {k: v for k, v in c.medidas.items() if k not in ("inicio", "entrada", "fin")},
        }
        for k in ("rescate", "guardada"):
            if k in datos["medidas"]:
                datos[k] = datos["medidas"].pop(k)
        self.historial.append(c.tecnica.nombre)
        self.tocadas.append(b.id)
        self.avisar(f"  {datos['en_sesion'][0]:6.0f} s  {b.nombre} ({c.tecnica.nombre}{', PEDIDO' if atendido else ''})")
        e.a, e.g, e.cursor, e.reloj = b, gb, sigue, t0 + largo
        e.tipo, e.turno = c.tipo, e.turno + (atendido is None)
        e.entro = (paso.sigue - (paso.union - c.medidas["entrada"])) / FS
        self.bib.soltar([b])
        return datos

    def partes(self, inicio: str, minutos: float, pedidos: list[Pedido] = ()):
        """Entrega cada `Parte` de la sesión apenas queda decidida."""
        d, e = self.cfg["dj"], self.empezar(inicio)
        pendientes = sorted(pedidos, key=lambda p: p.segundo)
        fin_sesion = minutos * 60
        while True:
            a, beat = e.a, 60 / float(e.a.huella["bpm"])
            libre, normal, tope = self.ventana(e)
            ahora = lambda s: (e.reloj + s * FS - e.cursor) / FS     # segundo de la sesión para un segundo de la canción
            paso, atendido = None, None
            ultimo = ahora(normal[0]) >= fin_sesion
            if pendientes and pendientes[0].segundo < ahora(normal[1]):
                pedido = pendientes[0]
                en_cancion = e.cursor / FS + pedido.segundo - e.reloj / FS
                antes = en_cancion - d["atender_s"]
                if antes > normal[0] + 5:
                    # Todavía cabe un cambio normal, pero no pegado al pedido: la canción nueva lo haría esperar
                    paso = self.buscar_paso(a, e.fichas, normal[0], antes, e.g, False, ola=self.ola(e))
                if paso is None:
                    pend, nuevo = self.bib.pedir(pedido.texto)
                    if len(pend) == 1 and pend[0]["id"] == a.id:
                        pendientes.pop(0)
                        continue
                    paso = self.paso_pedido(e, pend, max(libre, en_cancion + 4 * beat), tope)
                    if paso:
                        pendientes.pop(0)
                        e.fichas, atendido = self.bib.generos()[nuevo], pedido
                    else:
                        self.avisar(f"  '{pedido.texto}' no se deja mezclar con {a.nombre}: se intenta otra vez con la siguiente")
                        # Se cambia antes de lo normal, pero nunca antes de que se hiciera el pedido
                        cuanto = max(libre, en_cancion + 4 * beat, min(normal[0], e.entro + 0.6 * (normal[0] - e.entro)))
                        normal = min(cuanto, tope), min(tope, max(normal[1], cuanto + 20))
            elif ultimo:
                break
            if paso is None:
                paso = self.paso_normal(e, normal, tope)
            if paso is None:
                self.avisar(f"  {a.nombre}: no hay ninguna salida válida, termina aquí")
                break
            cuerpo = Parte("cancion", a.capas[:, e.cursor: paso.origen].sum(0) * e.g, a.nombre, a.genero, e.reloj / FS)
            trozo, gb, sigue = self.coser(e, paso)
            datos = self.avanzar(e, paso, len(trozo), gb, sigue, atendido)
            yield cuerpo
            yield Parte("transicion", trozo, e.a.nombre, e.a.genero, (e.reloj - len(trozo)) / FS, datos)
        # Final: 20 s más de la última canción con salida suave
        cola = e.a.capas[:, e.cursor: e.cursor + int(max(20.0, fin_sesion - e.reloj / FS) * FS)].sum(0) * e.g
        n = min(len(cola), 8 * FS)
        if n:
            cola[-n:] *= np.linspace(1, 0, n, dtype=np.float32)[:, None] ** 2
        yield Parte("final", cola, e.a.nombre, e.a.genero, e.reloj / FS)

    def tocar(self, inicio: str, minutos: float, pedidos: list[Pedido] = ()) -> dict:
        piezas, pasos, canciones = [], [], []
        for p in self.partes(inicio, minutos, pedidos):
            piezas.append(p.audio)
            if not canciones:
                canciones.append({"nombre": p.cancion, "genero": p.genero, "segundo": 0.0})
            if p.paso:
                pasos.append(p.paso)
                canciones.append({"nombre": p.cancion, "genero": p.genero, "segundo": p.paso["en_sesion"][1]})
        x = np.concatenate(piezas).astype(np.float32)
        pico = float(np.abs(x).max())
        if pico > self.cfg["motor"]["pico_maximo"]:
            x *= self.cfg["motor"]["pico_maximo"] / pico
        return {"audio": x, "pasos": pasos, "canciones": canciones, "rechazadas": self.rechazos}


def crear(cfg: dict, inicio: str, minutos: float, pedidos: list[Pedido], perfil_pedido=None, semilla: int = 1, avisar=print) -> Path:
    from dj_auto.analisis.beats import DetectorBeats

    perfil = elegir_perfil(cfg, perfil_pedido)
    limitar_equipo(perfil)
    t0 = time.perf_counter()
    dj = DJ(cfg, perfil, DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"]), semilla, avisar)
    for p in pedidos:
        dj.bib.pedir(p.texto)   # avisa ya si un pedido no existe
    r = dj.tocar(inicio, minutos, pedidos)
    x, segundos = r.pop("audio"), time.perf_counter() - t0
    nombre = re.sub(r"[^\w-]+", "-", "sesion-" + "-".join([inicio] + [p.texto for p in pedidos])).strip("-")[:80]
    destino = carpeta_libre(carpeta(cfg, "salidas") / "mezclas" / f"{nombre}__s{semilla}", carpeta(cfg, "evaluacion") / "escuchas.jsonl")
    destino.mkdir(parents=True, exist_ok=True)
    for viejo in destino.glob("*.wav"):
        viejo.unlink()
    sf.write(destino / "sesion.wav", x, FS, subtype="PCM_16")
    mezclas = []
    for n, p in enumerate(r["pasos"], 1):
        # Cada cambio también va aparte, para poder votarlo solo
        i, e, f = p["en_sesion"]
        desde = max(0.0, i - 12)
        archivo = f"{n}-{p['tecnica'].replace(' ', '-')}.wav"
        sf.write(destino / archivo, x[int(desde * FS): int((f + 18) * FS)], FS, subtype="PCM_16")
        mezclas.append(p | {"archivo": archivo, "medidas": p["medidas"] | {
            "inicio_s": round(i - desde, 2), "entrada_s": round(e - desde, 2), "fin_s": round(f - desde, 2)}})
    reporte = {"a": inicio, "b": "sesión continua", "completa": "sesion.wav", "minutos": round(len(x) / FS / 60, 1),
               "canciones": r["canciones"], "perfil": perfil.nombre, "semilla": semilla, "rechazadas": r["rechazadas"], "motivos_rechazo": dict(dj.motivos.most_common()),
               "segundos": {"total": round(segundos, 1)}, "mezclas": mezclas}
    (destino / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1, default=_simple), "utf-8")
    avisar(f"{len(r['canciones'])} canciones, {reporte['minutos']} min en {destino} ({segundos:.0f} s)")
    return destino
