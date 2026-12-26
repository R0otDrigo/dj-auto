"""Aprende de mezclas hechas por DJs: archivos largos que la persona deja en `mezclas_dj/`. Todo pasa en esta PC.

De cada cambio se guarda solo lo medido (cuándo pasa cada instrumento, cuánto dura, dónde sale y entra), nunca el audio. Si las dos
canciones están en la biblioteca se mide todo; si no, solo batería, bajo y melodía (`mezcla_ciega`). Los planes que salen de ahí son
padres de fusiones nuevas, junto a los votados como buenos.
Un DJ enseña cómo se hace; qué gusta lo siguen diciendo los votos.
"""

from __future__ import annotations

import shutil
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np

from dj_auto import audio as au, diario
from dj_auto.analisis import mezcla_ciega, mezcla_dj as md
from dj_auto.analisis.capas import FS
from dj_auto.config import carpeta
from dj_auto.motor import oficio

VERSION = 2
PARECIDO = 1        # de los rasgos guardados junto a cada canción
_cache: dict[str, tuple] = {}


def archivo(cfg: dict) -> Path:
    return carpeta(cfg, "evaluacion") / "mezclas_dj.jsonl"


def leidas(cfg: dict) -> dict[str, dict]:
    """La última lectura de cada mezcla, por su identificador."""
    p = archivo(cfg)
    marca = (str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else None
    if _cache.get("leidas", (0,))[0] != marca:
        _cache["leidas"] = marca, {x["id"]: x for x in diario.leer(p) if x.get("version") == VERSION and "id" in x}
    return _cache["leidas"][1]


def cambios(cfg: dict) -> list[dict]:
    """Los cambios medidos que pueden enseñar. Los de la prueba a ciegas no: si no, la prueba no probaría nada."""
    from dj_auto.motor import aprender

    x = leidas(cfg)
    if _cache.get("cambios", (0,))[0] is not x:
        aparte = aprender.reservadas(cfg) if x else set()
        _cache["cambios"] = x, [c for y in x.values() for c in y["cambios"] if not aprender.es_reservada(cfg, c, aparte=aparte)]
    return _cache["cambios"][1]


def _juntas(cfg: dict, c: dict) -> int:
    """Compases en que suenan las dos. Sin conocer las canciones, el plan puede ser largo y que una empiece cuando la otra ya terminó."""
    if c.get("ciego") and "bpm_a" in c:
        lejos = min(abs(c["bpm_b"] / c["bpm_a"] * x - 1) for x in (0.5, 1, 2))
        if lejos > cfg["maestros"]["tempo_junto"]:       # a tempos distintos no se puede fundir: eso se midió mal
            return 0
    return min(c.get("juntas", c["plan"]["compases"]), c["plan"]["compases"])


def fundidos(cfg: dict) -> list[dict]:
    """Los cambios donde las dos canciones conviven. Los cortes se cuentan, pero no enseñan: aquí se busca fundir."""
    mc = cfg["maestros"]
    return [c for c in cambios(cfg) if c.get("plan") and _juntas(cfg, c) >= mc["puente_minimo"] and c["plan"]["compases"] <= mc["puente_maximo"]]


def guias(cfg: dict, sobre: bool = False, ga: str = "", gb: str = "") -> list[dict]:
    """Planes de DJs para armar fusiones. `sobre`: los que dejan cantar a A hasta el final. Si hay bastantes entre esos dos géneros, solo esos."""
    from dj_auto.motor.estilos import clave

    r = [(c["plan"], clave(*c["generos"])) for c in fundidos(cfg) if (c["plan"].get("calla", 0) >= c["plan"]["compases"]) == sobre]
    propios = [p for p, k in r if k == clave(ga or "", gb or "")]
    return propios if r and len(propios) >= cfg["maestros"]["del_genero"] else [p for p, _ in r]


def juntan(cfg: dict) -> Counter:
    """Cuántas veces los DJs pasaron de un género a otro, en cualquier sentido."""
    from dj_auto.motor.estilos import clave

    return Counter(clave(*c["generos"]) for c in cambios(cfg) if all(c["generos"]))


def gusto_largo(cfg: dict, beats: int) -> float | None:
    """De 0 a 1: qué tan usual es ese largo entre los DJs. Con pocos cambios medidos no opina.

    Los cambios entre canciones que no se conocen no cuentan: ahí el largo sale corto, porque el principio y el final de un relevo lento no se notan.
    """
    x = np.array([c["plan"]["compases"] for c in fundidos(cfg) if not c.get("ciego")], float)
    if not len(x) or len(x) < cfg["maestros"]["cambios_minimos"]:
        return None
    usual = lambda n: float(np.exp(-0.5 * ((np.log2(x) - np.log2(max(1.0, n))) / 0.5) ** 2).mean())
    return usual(beats / 4) / max(usual(n) for n in (2, 4, 8, 12, 16, 24, 32, beats / 4))


def resumen(cfg: dict) -> dict:
    """Lo aprendido, para la ventana y la consola."""
    x, c = list(leidas(cfg).values()), cambios(cfg)
    con = [y for y in c if y.get("plan")]
    unidos = fundidos(cfg)
    media = lambda v: round(float(np.median(v)), 1) if len(v) else None
    ref = oficio.referencia(cfg)
    return {"mezclas": len(x), "oficio": len(ref["rarezas"]) if ref else 0, "horas": round(sum(y["duracion_s"] for y in x) / 3600, 1), "canciones": sum(len(y["canciones"]) for y in x),
            "sin_nombre_s": round(sum(y["sin_nombre_s"] for y in x)), "cambios": len(c), "fundidos": len(unidos),
            "compases": media([_juntas(cfg, y) for y in unidos]), "sin_voz_s": media([y["sin_voz_s"] for y in con if "sin_voz_s" in y]), "ciegos": sum(bool(y.get("ciego")) for y in c), "suena_s": media([y["suena_s"] for y in c if y.get("suena_s")]),
            "cortes": sum(_juntas(cfg, y) < cfg["maestros"]["puente_minimo"] for y in con), "basta": sum(not y.get("ciego") for y in unidos) >= cfg["maestros"]["cambios_minimos"],
            "generos": [{"a": a, "b": b, "veces": n} for (a, b), n in Counter(tuple(sorted(y["generos"])) for y in c if all(y["generos"]) and y["generos"][0] != y["generos"][1]).most_common(6)]}


def tramos_en_palabras(tramos: list, cuantos: int = 8) -> str:
    """De qué minuto a qué minuto suena algo que no está en la biblioteca, para saber qué canciones agregar."""
    reloj = lambda s: f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
    resto = f" y {len(tramos) - cuantos} más" if len(tramos) > cuantos else ""
    return ", ".join(f"{reloj(a)} a {reloj(b)}" for a, b in tramos[:cuantos]) + resto


def contar(cfg: dict) -> str:
    """Lo aprendido, en palabras."""
    r, coma = resumen(cfg), lambda x: str(x).replace(".", ",")
    if not r["mezclas"]:
        return "Todavía no leí ninguna mezcla de DJ."
    s = [f"Mezclas de DJs: {r['mezclas']} ({coma(r['horas'])} horas), con {r['canciones']} canciones tuyas reconocidas y {r['cambios']} cambios medidos."]
    if r["fundidos"]:
        s.append(f"En {r['fundidos']} las dos canciones conviven, unos {coma(r['compases'])} compases. De ahí salen ideas para las fusiones" + ("." if r["basta"] else
                 f"; el largo todavía no lo copio: hacen falta {cfg['maestros']['cambios_minimos']} entre canciones que tengas."))
    if r["cortes"]:
        s.append(f"En {r['cortes']} el DJ corta de golpe, o una termina y la otra empieza. Esos los cuento, pero no los imito.")
    if r["oficio"]:
        s.append(f"Cada mezcla que armo se compara con {r['oficio']} cambios de DJ: mientras más se parezca a lo que ellos hacen, más chance tiene de salir.")
    if r["suena_s"]:
        s.append(f"Cada canción suena unos {r['suena_s']:.0f} s.")
    if r["sin_nombre_s"] > 60:
        s.append(f"No reconocí {r['sin_nombre_s'] / 60:.0f} minutos: son canciones que no tienes, o muy cambiadas." + (
            f" De ahí salen {r['ciegos']} cambios: aprendo cuándo pasa cada instrumento, pero no la voz." if r["ciegos"] else ""))
    return "\n".join(s)


# --- Leer una mezcla ---

def _a_wav(origen: Path, destino: Path) -> None:
    """Un MP3 no deja saltar a un segundo exacto. En WAV sí, y así nunca hay que tener tres horas en memoria."""
    r = subprocess.run([au.buscar_ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(origen), "-map", "0:a:0", "-ac", "2", "-ar", str(FS), "-c:a", "pcm_s16le",
                        "-rf64", "auto", str(destino)], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode or not destino.exists():
        detalle = r.stderr.decode("utf-8", "replace").strip().splitlines()
        if any("No space left" in x for x in detalle):
            raise au.ErrorAudio("el disco está lleno: para leer una mezcla de 3 horas hacen falta 2 GB libres")
        raise au.ErrorAudio(f"no se puede leer ({detalle[-1] if detalle else 'sin audio'})")


def _trozo(wav: Path, desde: float, hasta: float) -> np.ndarray:
    import soundfile as sf

    with sf.SoundFile(wav) as f:
        a, b = max(0, int(desde * FS)), min(f.frames, int(hasta * FS))
        f.seek(a)
        return f.read(max(0, b - a), dtype="float32", always_2d=True)


def _escuchar(cfg: dict, wav: Path, dura: float, detector, separador, avisar) -> dict[str, np.ndarray]:
    """Toda la mezcla beat por beat: cuándo cae, si es el primero del compás, sus rasgos, sus notas y la potencia de cada instrumento.

    Va por trozos que se pisan un poco: cada uno puede tener su propio tempo, y así nunca hay más de un trozo en memoria.
    """
    import soxr

    largo, borde = cfg["maestros"]["trozo_s"], 15.0
    partes: list[dict] = []
    for n, desde in enumerate(np.arange(0, dura, largo)):
        avisar("escucha", float(desde), dura)
        ini, hasta = max(0.0, float(desde) - borde), min(dura, float(desde) + largo)
        x = _trozo(wav, ini, hasta + borde)
        if len(x) < 8 * FS or np.abs(x).max() < 1e-3:
            continue
        beats = detector.analizar(x, FS)
        t = np.asarray(beats.tiempos)
        if len(t) < 16:
            continue
        capas, bordes = separador.separar(x), np.append(t, t[-1] + np.median(np.diff(t[-9:])))
        y = {"tiempos": t + ini, "unos": np.asarray(beats.unos, bool), "rasgos": md.rasgos(soxr.resample(x.mean(1), FS, FS // 2), FS // 2, t),
             "notas": mezcla_ciega.notas(capas, bordes), "bandas": np.stack([md.bandas(c, bordes) for c in capas], 1), "golpes": oficio.golpes(capas[md.BATERIA], bordes)}
        q = (y["tiempos"] >= desde) & (y["tiempos"] < hasta)
        if partes and q.any() and y["tiempos"][q][0] - partes[-1]["tiempos"][-1] < 0.5 * np.median(np.diff(t)):    # el mismo golpe visto desde los dos lados
            q[np.flatnonzero(q)[0]] = False
        if q.any():
            partes.append({k: v[q] for k, v in y.items()})
    if not partes:
        raise au.ErrorAudio("no se encontró un ritmo que seguir")
    return {k: np.concatenate([p[k] for p in partes]) for k in partes[0]}


def _parecido(cancion) -> np.ndarray:
    """Rasgos de una canción de la biblioteca, guardados junto a su análisis."""
    import soxr

    t = cancion.huella["tiempos"]
    p = cancion.carpeta / "parecido.npz"
    try:
        x = np.load(p)
        if x["version"] == PARECIDO and np.array_equal(x["tiempos"], t):
            return x["rasgos"]
    except (OSError, ValueError, KeyError):
        pass
    r = md.rasgos(soxr.resample(cancion.capas.sum(0).mean(1), FS, FS // 2), FS // 2, t)
    cancion.soltar()
    temporal = p.with_name("parecido.tmp.npz")
    np.savez(temporal, version=PARECIDO, tiempos=t, rasgos=r)
    temporal.replace(p)
    return r


def reconocer(cfg: dict, mezcla: np.ndarray, canciones: list) -> list[dict]:
    """Los tramos de la mezcla con su canción. Lo que no se reconoce se vuelve a buscar por si el DJ le cambió el tono."""
    mc = cfg["maestros"]
    p, j = (np.stack(x) for x in zip(*(md.alinear(md.comparable(mezcla), md.comparable(_parecido(c)), mc["ventana_beats"]) for c in canciones)))
    falta = p.max(0) < mc["parecido_minimo"]
    if falta.sum() >= 2 * mc["tramo_beats"]:
        for tono in (-1, 1, -2, 2):
            for n, c in enumerate(canciones):
                p2, j2 = md.alinear(md.comparable(mezcla), md.comparable(_parecido(c), tono), mc["ventana_beats"])
                q = falta & (p2 > p[n])
                p[n, q], j[n, q] = p2[q], j2[q]
    return md.tramos(p, j, cfg)


def _parte(h: dict, beat: int) -> str:
    """El nombre de la sección de una canción en ese beat."""
    c = int(np.searchsorted(h["compases"], beat, side="right")) - 1
    return next((s["nombre"] for s in h["secciones"] if s["desde"] <= c < s["hasta"]), "")


def medir(cfg: dict, wav: Path, tm: np.ndarray, x: dict, y: dict, a, b, separador) -> dict | None:
    """Un cambio de `a` a `b`: x, y son sus tramos en la mezcla. None si no se puede medir."""
    mc = cfg["maestros"]
    i0, i1 = max(x["desde"], x["hasta"] - mc["mira_beats"]), min(y["hasta"], y["desde"] + mc["mira_beats"], len(tm) - 1)
    i0, i1 = max(i0, y["desde"] - 2 * mc["mira_beats"]), min(i1, x["hasta"] + 2 * mc["mira_beats"])
    if i1 - i0 < 40:
        return None
    ha, hb, beats = a.huella, b.huella, np.arange(i0, i1 + 1)

    # En qué beat de cada canción va cada beat de la mezcla. Fuera de su tramo se supone que siguió igual
    va = {id(h): beats - z["corre"][np.clip(beats, z["desde"], z["hasta"] - 1) - z["desde"]] for h, z in ((ha, x), (hb, y))}

    def suyo(h: dict) -> np.ndarray:
        q = va[id(h)][primero:]
        return np.where((q >= 0) & (q < len(h["tiempos"])), h["tiempos"][np.clip(q, 0, len(h["tiempos"]) - 1)], np.nan)

    # Los compases se cuentan con los de B, que es la que queda sonando
    q = va[id(hb)]
    unos = np.flatnonzero((q >= 0) & (q < len(hb["unos"])) & np.asarray(hb["unos"])[np.clip(q, 0, len(hb["unos"]) - 1)])
    primero = int(np.bincount(unos % 4, minlength=4).argmax()) if len(unos) else 0
    beats, i0 = beats[primero:], i0 + primero
    ini = max(0.0, float(tm[i0]) - 0.5)
    capas = separador.separar(_trozo(wav, ini, float(tm[i1]) + 0.5))
    ca, cb = md.volumenes(capas, a.capas, b.capas, tm[beats] - ini, suyo(ha), suyo(hb))
    p = md.plan(ca, cb)
    if p is None:
        return None
    en = i0 + 4 * p.pop("inicio")
    fin = min(len(tm) - 1, en + 4 * p["compases"])
    beat = float(np.median(np.diff(tm[i0: i1 + 1])))
    return {"minuto": round(float(tm[min(en, len(tm) - 1)]) / 60, 2), "dura_s": round(float(tm[fin] - tm[min(en, len(tm) - 1)]), 1), "plan": p,
            "sin_voz_s": round(md.rato_sin_voz(ca, cb) * 4 * beat, 1), "bpm": round(60 / beat, 1), "bpm_a": round(ha["bpm"], 1), "bpm_b": round(hb["bpm"], 1),
            "sale": _parte(ha, en - x["corre"][-1]), "entra": _parte(hb, fin - y["corre"][0])}


def medir_sin_nombre(cfg: dict, x: dict[str, np.ndarray], partes: list[dict], canciones: list, medidos: list[tuple[int, int]]) -> list[dict]:
    """Los cambios donde falta conocer alguna de las dos canciones. `partes`: lo reconocido. `medidos`: tramos de beats ya medidos con sus canciones."""
    tm, r, cerca = x["tiempos"], [], cfg["maestros"]["mira_beats"] // 2
    todos = mezcla_ciega.cortes(x["bandas"], x["notas"], cfg)
    for a, c, b in zip([0, *todos], todos, [*todos[1:], len(tm)]):
        dentro = any(p["desde"] + cerca <= c < p["hasta"] - cerca for p in partes)       # en medio de una canción conocida no hay cambio
        if dentro or any(i <= c <= j for i, j in medidos) or (m := mezcla_ciega.medir(x["bandas"], x["unos"], c, (a, b))) is None:
            continue
        # De quién es cada lado, si se reconoció
        antes = next((canciones[p["cancion"]] for p in partes if p["desde"] < c - cerca and p["hasta"] >= c - cerca), None)
        luego = next((canciones[p["cancion"]] for p in partes if p["desde"] <= c + cerca and p["hasta"] > c + cerca), None)
        lado = lambda i, j: round(60 / float(np.median(np.diff(tm[max(0, i): j]))), 1)
        ini, fin = m["inicio"], min(len(tm) - 1, m["inicio"] + 4 * m["plan"]["compases"])
        r.append({"a": antes.nombre if antes else "", "b": luego.nombre if luego else "", "ids": [z.id if z else None for z in (antes, luego)],
                  "generos": [z.genero if z else "" for z in (antes, luego)], "ciego": True, "juntas": m["juntas"], "minuto": round(float(tm[ini]) / 60, 2),
                  "dura_s": round(float(tm[fin] - tm[ini]), 1), "plan": m["plan"], "bpm_a": lado(c - 64, c - 16), "bpm_b": lado(c + 16, c + 64)})
    return r


def leer_mezcla(cfg: dict, ruta: Path, canciones: list, detector, separador, avisar=lambda *_: None, id: str | None = None) -> dict:
    """Todo lo que se sabe de una mezcla. `avisar(etapa, hecho, total)` se llama seguido: si lanza una excepción, se deja de leer."""
    import soundfile as sf

    lugar = carpeta(cfg, "salidas") / "leyendo"      # siempre el mismo: si algo lo cortó, lo que quedó se borra aquí
    shutil.rmtree(lugar, ignore_errors=True)
    lugar.mkdir(parents=True)
    try:
        wav = lugar / "mezcla.wav"
        avisar("abre", 0, 1)
        _a_wav(ruta, wav)
        dura = sf.info(wav).duration
        todo = _escuchar(cfg, wav, dura, detector, separador, avisar)
        tm = todo["tiempos"]
        avisar("reconoce", 0, 1)
        partes = reconocer(cfg, todo["rasgos"], canciones)
        medidos, donde, mira = [], [], cfg["maestros"]["mira_beats"]
        for n, (x, y) in enumerate(zip(partes, partes[1:]), 1):
            avisar("mide", n, len(partes) - 1)
            if y["desde"] - x["hasta"] > cfg["maestros"]["hueco_beats"]:     # en medio sonó algo que no está en la biblioteca
                continue
            a, b = canciones[x["cancion"]], canciones[y["cancion"]]
            try:
                r = medir(cfg, wav, tm, x, y, a, b, separador)
            finally:
                a.soltar(), b.soltar()
            if r:
                donde.append((x["hasta"] - mira, y["desde"] + mira))
                medidos.append({"a": a.nombre, "b": b.nombre, "ids": [a.id, b.id], "generos": [a.genero, b.genero], "suena_s": round(float(tm[x["hasta"] - 1] - tm[x["desde"]]), 1)} | r)
        medidos = sorted(medidos + medir_sin_nombre(cfg, todo, partes, canciones, donde), key=lambda c: c["minuto"])
        for c in medidos:       # cómo suena cada cambio, para comparar con él las mezclas del programa
            if x := oficio.medidas(_cerca(todo, 60 * c["minuto"], c["dura_s"]), 60 * c["minuto"], 60 * c["minuto"] + c["dura_s"]):
                c["suena"] = x
    finally:
        shutil.rmtree(lugar, ignore_errors=True)
    fin = lambda x: float(tm[min(x["hasta"], len(tm) - 1)])
    conocido = sum(fin(x) - float(tm[x["desde"]]) for x in partes)
    bordes = zip([0.0, *(fin(x) for x in partes)], [*(float(tm[x["desde"]]) for x in partes), dura])
    return {"id": id or au.huella_archivo(ruta), "version": VERSION, "archivo": ruta.name, "duracion_s": round(dura, 1), "sin_nombre_s": round(max(0.0, dura - conocido), 1),
            "faltan": [[round(x), round(y)] for x, y in bordes if y - x >= 30], "biblioteca": len(canciones),
            "canciones": [{"id": canciones[x["cancion"]].id, "nombre": canciones[x["cancion"]].nombre, "minuto": round(float(tm[x["desde"]]) / 60, 2), "parecido": round(x["parecido"], 2)} for x in partes],
            "cambios": medidos}


def _cerca(todo: dict[str, np.ndarray], desde: float, dura: float, lado: float = 36.0) -> dict[str, np.ndarray]:
    """Los beats alrededor de un cambio. Lo normal de cada canción se mide ahí mismo, no contra toda la noche."""
    q = (todo["tiempos"] >= desde - lado) & (todo["tiempos"] <= desde + dura + lado)
    return {k: v[q] for k, v in todo.items()}


def pendientes(cfg: dict, rutas: list[Path] | None = None) -> list[tuple[Path, str]]:
    """Las mezclas que faltan leer. Una ya leída vuelve si le faltaban nombres y la biblioteca creció."""
    from dj_auto.ficha import Biblioteca

    listas, antes = len(Biblioteca(carpeta(cfg, "biblioteca")).lista()), leidas(cfg)
    r = []
    for p in rutas if rutas is not None else au.listar(carpeta(cfg, "mezclas_dj"), cfg["audio"]["extensiones"]) if carpeta(cfg, "mezclas_dj").is_dir() else []:
        id = au.huella_archivo(p)
        x = antes.get(id)
        if x is None or (x["sin_nombre_s"] > cfg["maestros"]["sin_nombre_s"] and listas > x["biblioteca"]):
            r.append((p, id))
    return r


def aprender_de(cfg: dict, rutas: list[Path] | None = None, perfil_pedido: str | None = None, avisar=print, paso=lambda *_: None) -> dict:
    """Lee las mezclas nuevas y guarda cada una al terminarla. `paso(numero, total, nombre, etapa, hecho, de)` cuenta el avance."""
    from dj_auto.analisis.beats import DetectorBeats
    from dj_auto.analisis.capas import Separador
    from dj_auto.config import elegir_perfil
    from dj_auto.ficha import Biblioteca
    from dj_auto.huella.cancion import ErrorCancion, preparar

    faltan, r = pendientes(cfg, rutas), {"nuevas": 0, "errores": [], "cambios": 0, "faltan": []}
    if not faltan:
        return r
    perfil, canciones = elegir_perfil(cfg, perfil_pedido), []
    for f in Biblioteca(carpeta(cfg, "biblioteca")).lista():
        paso(0, len(faltan), "", "biblioteca", len(canciones), 0)
        try:
            ficha = Biblioteca(carpeta(cfg, "biblioteca")).leer(f["id"])
            canciones.append(preparar(cfg, ficha, perfil)[0])
        except (ErrorCancion, OSError) as e:
            avisar(f"  {f['ruta']}: no se puede comparar ({e})")
    if not canciones:
        raise ValueError("Primero agrega música: la mezcla se compara con tus canciones ya preparadas.")
    detector = DetectorBeats(perfil, carpeta(cfg, "modelos"), cfg["beats"])
    separador = Separador(carpeta(cfg, "modelos"), perfil.dispositivo, cfg["capas"])
    for n, (ruta, id) in enumerate(faltan, 1):
        try:
            x = leer_mezcla(cfg, ruta, canciones, detector, separador, lambda etapa, hecho, de: paso(n, len(faltan), ruta.stem, etapa, hecho, de), id)
        except au.ErrorAudio as e:
            r["errores"].append((ruta.name, str(e)))
            avisar(f"  {ruta.name}: {e}")
            continue
        diario.anotar(archivo(cfg), x)
        r["nuevas"], r["cambios"] = r["nuevas"] + 1, r["cambios"] + len(x["cambios"])
        r["faltan"].append((ruta.name, x["faltan"]))
        avisar(f"  {ruta.name}: {len(x['canciones'])} canciones reconocidas, {len(x['cambios'])} cambios medidos" + (f". No reconocí: {tramos_en_palabras(x['faltan'])}" if x["faltan"] else ""))
    return r
