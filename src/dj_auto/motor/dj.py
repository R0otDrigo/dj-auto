"""DJ continuo: elige canciones que combinan, las mezcla una tras otra y atiende pedidos."""

from __future__ import annotations

import copy
import json
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from dj_auto.config import carpeta, elegir_perfil, limitar_equipo
from dj_auto.ficha import Biblioteca, genero
from dj_auto.huella.cancion import preparar
from dj_auto.motor import medir
from dj_auto.motor.estirar import FS
from dj_auto.motor.matriz import _parecido_tonal
from dj_auto.motor.mezclar import explicar, generar, puntuar, repartir, tiempo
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


class Biblioteca_DJ:
    """Canciones listas, cargadas solo cuando hacen falta."""

    def __init__(self, cfg: dict, perfil):
        self.cfg, self.perfil = cfg, perfil
        self.fichas = Biblioteca(carpeta(cfg, "biblioteca")).todas()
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


def cercania(a: dict, ficha: dict, h: dict | None) -> float:
    """Comparación rápida entre canciones, para no estudiar a fondo una biblioteca enorme."""
    r = np.log2(float(a["bpm"]) / ficha["bpm"])
    r = min(abs(r), abs(r - 1), abs(r + 1))
    return float(np.exp(-((r / 0.09) ** 2))) + (0.5 * _parecido_tonal(a["tono"], h["tono"]) if h else 0.25)


def _con(cfg: dict, a, desde: float, hasta: float) -> dict:
    """Copia de la configuración que solo permite salir de A entre dos segundos."""
    c = copy.copy(cfg)
    d = float(a.huella["duracion"])
    c["motor"] = cfg["motor"] | {"salida_a": [desde / d, min(1.0, hasta / d)], "resto_b_s": cfg["dj"]["resto_b_s"]}
    return c


def unir(r, cruda_b: np.ndarray, total: int) -> tuple[int, int]:
    """Beat del final donde B ya va sola y a su tempo: (muestra en la transición, muestra en B)."""
    destino, orig = np.round(r.colocada.destino).astype(int), np.round(r.colocada.origen).astype(int)
    k = int(np.flatnonzero(destino <= total - int(0.4 * FS))[-1])
    p, q, n, margen = int(destino[k]), int(orig[k]), int(0.05 * FS), int(0.006 * FS)
    # Ajuste fino: que la onda siga en fase y no se note la costura
    x = r.b.sum(0)[p: p + n].mean(1)
    y = cruda_b[max(0, q - margen): q + n + margen].mean(1)
    if len(y) >= n + 2 * margen and np.abs(x).max() > 1e-4:
        c = np.correlate(y, x, "valid")
        e = np.sqrt(np.convolve(y ** 2, np.ones(n), "valid") + 1e-9)
        q += int(np.argmax(c / e)) - margen
    return p, q


class DJ:
    def __init__(self, cfg: dict, perfil, detector, semilla: int = 1, avisar=print):
        self.cfg, self.perfil, self.detector, self.avisar = cfg, perfil, detector, avisar
        self.bib = Biblioteca_DJ(cfg, perfil)
        self.azar = np.random.default_rng(semilla)
        self.historial: list[str] = []
        self.tocadas: list[str] = []
        self.rechazos = 0

    def primera(self, fichas: list[dict]):
        """Empieza con energía media: así queda lugar para subir. Entre las tres más cercanas, al azar."""
        listas = [self.bib.cargar(f) for f in fichas]
        ritmo = np.array([np.median(c.huella["f_densidad"]) + 0.02 * c.huella["lufs"] for c in listas])
        orden = np.argsort(np.abs(ritmo - np.median(ritmo)))[:3]
        return listas[int(self.azar.choice(orden))]

    def opciones(self, a, fichas: list[dict]) -> list[dict]:
        quedan = [f for f in fichas if f["id"] not in self.tocadas]
        if not quedan:  # ya sonaron todas: vuelven las más antiguas, nunca la actual
            quedan = [f for f in fichas if f["id"] != a.id]
            quedan.sort(key=lambda f: max(k for k, x in enumerate(self.tocadas) if x == f["id"]))
            quedan = quedan[: max(1, len(quedan) // 2)]
        h = {i: c.huella for (i, _), c in self.bib.listas.items()}
        quedan.sort(key=lambda f: -cercania(a.huella, f, h.get(f["id"])))
        return quedan[: self.cfg["dj"]["vecinas"]]

    def buscar_paso(self, a, fichas: list[dict], desde: float, hasta: float, ganancia: float, pronto: bool, simples: bool = False,
                    cuidar_coro: bool = True, insistir: bool = False) -> Paso | None:
        """La mejor transición válida desde A entre esos segundos. `simples`: solo técnicas que no superponen los dos ritmos."""
        d, cfg = self.cfg["dj"], _con(self.cfg, a, desde, hasta)
        todas = []
        for f in self.opciones(a, fichas):
            b = self.bib.cargar(f, float(a.huella["bpm"]))
            cs, _, m = generar(a, b, cfg, cuidar_coro, False)
            if not cs:
                continue
            # B debe tener después una buena salida: que su momento hit quepa entero
            hits = b.huella["hits"]
            futuro = float(hits[:, 2].max()) if len(hits) else 0.0
            if simples:
                cs = [c for c in cs if not c.tecnica.mezcla_larga]
            for c in repartir(cs, 6):
                c.espera = float(a.huella["tiempos"][a.huella["frag"][c.i]]) - desde
                c.orden = c.previo + d["mirar_adelante"] * futuro - (0.25 * c.espera / max(1.0, hasta - desde) if pronto else 0)
                c.orden -= (0.04 if c.tecnica.nombre == "inventada" else 0.08) * self.historial[-2:].count(c.tecnica.nombre)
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
        for _, (c, b, m) in cola:
            if len(validas) >= d["opciones"] or n >= d["renders_max"] and validas or n >= 2 * d["renders_max"]:
                break
            clave = a.id, b.id, c.tecnica.nombre
            if corridas.get(clave, 0) >= (5 if insistir else 2):
                continue  # el desvío del beat suele ser propio de la pareja: insistir igual no lo arregla
            n += 1
            r = c.tecnica.render(a, b, c.i, c.j, c.largo, m, cfg)
            c.medidas = medir.medir(r, a, b, self.detector, cfg)
            c.rotas = medir.reglas_rotas(c.medidas, r, cfg["reglas"])
            c.medidas.pop("audio")
            if c.rotas:
                self.rechazos += 1
                corridas[clave] = corridas.get(clave, 0) + any("beats separados" in x for x in c.rotas)
                continue
            c.factores["limpieza"] = medir.limpieza(c.medidas, r, cfg["reglas"])
            c.puntaje, c.factores = puntuar(c, self.historial, cfg)
            total = r.a.shape[1]
            p, q = unir(r, b.capas.sum(0), total)
            c.medidas |= {"inicio": r.inicio, "entrada": r.entrada, "fin": r.fin, "notas": r.notas, "receta": r.receta}
            k = int(a.huella["frag"][c.i])
            origen = int(round(muestras_beats(a.huella)[max(0, k - cfg["motor"]["antes_beats"])]))
            validas.append(Paso(b, c, (r.a.sum(0) + r.b.sum(0)) * ganancia, origen, p, q, c.espera))
        if not validas:
            return None
        puntos = np.array([v.candidata.puntaje + v.candidata.orden - v.candidata.previo for v in validas])
        prob = np.exp((puntos - puntos.max()) / 0.05)
        k = int(self.azar.choice(len(validas), p=prob / prob.sum()))
        validas[k].candidata.motivo = explicar(validas[k].candidata, k, len(validas))
        return validas[k]

    def tocar(self, inicio: str, minutos: float, pedidos: list[Pedido] = ()) -> dict:
        d, fichas_genero = self.cfg["dj"], None
        fichas, actual = self.bib.pedir(inicio)
        a = self.primera(fichas) if len(fichas) > 1 else self.bib.cargar(fichas[0])
        fichas_genero = self.bib.generos()[actual]
        pendientes = sorted(pedidos, key=lambda p: p.segundo)
        nivel = lambda c: float(10 ** ((self.cfg["motor"]["volumen_lufs"] - c.huella["lufs"]) / 20))
        g, cursor, entro, reloj = nivel(a), 0, 0.0, 0   # cursor y entro son de la canción; reloj es de la sesión
        self.tocadas.append(a.id)
        self.corridas = {}   # parejas y técnicas que ya se midieron fuera de beat: se recuerda toda la sesión
        piezas, pasos, canciones = [], [], [{"nombre": a.nombre, "genero": a.genero, "segundo": 0.0}]
        fin_sesion = minutos * 60
        while True:
            beat = 60 / float(a.huella["bpm"])
            libre = cursor / FS + (self.cfg["motor"]["antes_beats"] + 1) * beat   # antes de esto aún se cruza lo anterior
            tope = float(a.huella["duracion"]) - 12
            ahora = lambda s: (reloj + s * FS - cursor) / FS     # segundo de la sesión para un segundo de la canción
            paso, atendido = None, None
            normal = (max(libre, entro + d["minimo_s"]), min(tope, max(libre, entro + d["minimo_s"]) + d["maximo_s"] - d["minimo_s"]))
            ultimo = ahora(normal[0]) >= fin_sesion
            if pendientes and pendientes[0].segundo < ahora(normal[1]):
                pedido = pendientes[0]
                en_cancion = cursor / FS + pedido.segundo - reloj / FS
                if en_cancion > normal[0] + 5:
                    # Todavía cabe un cambio normal antes del pedido
                    paso = self.buscar_paso(a, fichas_genero, normal[0], en_cancion, g, False)
                if paso is None:
                    pend, nuevo = self.bib.pedir(pedido.texto)
                    if len(pend) == 1 and pend[0]["id"] == a.id:
                        pendientes.pop(0)
                        continue
                    desde = max(libre, en_cancion + 4 * beat)
                    # Si no hay mezcla válida pronto, se busca un poco más lejos antes de rendirse
                    lejos = 2.5 * d["atender_s"]
                    for ancho, simples, cuidar in ((d["atender_s"], False, True), (lejos, True, True), (lejos, False, False)):
                        paso = self.buscar_paso(a, pend, desde, min(tope, desde + ancho), g, True, simples, cuidar)
                        if paso:
                            break
                    if paso:
                        pendientes.pop(0)
                        fichas_genero, atendido = self.bib.generos()[nuevo], pedido
                    else:
                        self.avisar(f"  '{pedido.texto}' no se deja mezclar con {a.nombre}: se intenta otra vez con la siguiente")
            elif ultimo:
                break
            if paso is None:
                # Antes que cortar un coro, se busca más lejos en la canción
                for ancho, cuidar in ((normal[1], True), (tope, True), (tope, False)):
                    paso = self.buscar_paso(a, fichas_genero, normal[0], ancho, g, False, cuidar_coro=cuidar)
                    if paso:
                        break
            if paso is None:
                # Último recurso antes de callar la música: sin atajos, y si no, con cualquier canción de la biblioteca
                for opciones in (fichas_genero, self.bib.fichas):
                    self.corridas = {}
                    paso = self.buscar_paso(a, opciones, normal[0], tope, g, False, cuidar_coro=opciones is fichas_genero, insistir=True)
                    if paso:
                        break
            if paso is None:
                self.avisar(f"  {a.nombre}: no hay ninguna salida válida, termina aquí")
                break
            c, b = paso.candidata, paso.b
            piezas.append(a.capas[:, cursor: paso.origen].sum(0) * g)
            reloj += max(0, paso.origen - cursor)
            t0 = reloj
            gb = g * 10 ** (np.clip(a.huella["lufs"] - b.huella["lufs"], -9, 9) / 20)
            seg = lambda k: round((t0 + c.medidas[k]) / FS, 2)
            pasos.append({
                "a": a.nombre, "b": b.nombre, "tecnica": c.tecnica.nombre, "descripcion": c.tecnica.descripcion, "beats": c.largo,
                "sale_a": tiempo(a, c.i), "entra_b": tiempo(b, c.j), "puntaje": round(c.puntaje, 3),
                "factores": {k: round(v, 2) for k, v in c.factores.items()}, "motivo": c.motivo,
                "pedido": atendido and {"texto": atendido.texto, "segundo": atendido.segundo,
                                        "espera_s": round(seg("inicio") - atendido.segundo, 1)},
                "en_sesion": [seg("inicio"), seg("entrada"), seg("fin")], "medidas": {k: v for k, v in c.medidas.items() if k not in ("inicio", "entrada", "fin")},
            })
            cruce = int(0.012 * FS)
            cruda = b.capas[:, paso.sigue: paso.sigue + cruce].sum(0) * gb
            sube = np.linspace(0, 1, len(cruda), dtype=np.float32)[:, None]
            trozo = paso.audio[: paso.union + len(cruda)].copy()
            trozo[paso.union:] = trozo[paso.union:] * (1 - sube) + cruda * sube
            piezas.append(trozo)
            reloj += len(trozo)
            # `entro` es el segundo de B en que quedó al frente
            entro = (paso.sigue - (paso.union - c.medidas["entrada"])) / FS
            cursor = paso.sigue + len(cruda)
            self.historial.append(c.tecnica.nombre)
            self.tocadas.append(b.id)
            canciones.append({"nombre": b.nombre, "genero": b.genero, "segundo": pasos[-1]["en_sesion"][1]})
            self.avisar(f"  {pasos[-1]['en_sesion'][0]:6.0f} s  {b.nombre} ({c.tecnica.nombre}{', PEDIDO' if atendido else ''})")
            a, g = b, gb
            self.bib.soltar([a])
        # Final: 20 s más de la última canción con salida suave
        cola = a.capas[:, cursor: cursor + int(max(20.0, fin_sesion - reloj / FS) * FS)].sum(0) * g
        n = min(len(cola), 8 * FS)
        if n:
            cola[-n:] *= np.linspace(1, 0, n, dtype=np.float32)[:, None] ** 2
        piezas.append(cola)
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
               "canciones": r["canciones"], "perfil": perfil.nombre, "semilla": semilla, "rechazadas": r["rechazadas"],
               "segundos": {"total": round(segundos, 1)}, "mezclas": mezclas}
    (destino / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1, default=_simple), "utf-8")
    avisar(f"{len(r['canciones'])} canciones, {reporte['minutos']} min en {destino} ({segundos:.0f} s)")
    return destino
