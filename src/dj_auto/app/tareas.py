"""Trabajos largos que se piden desde la ventana: llevar la biblioteca a otra PC, hacer un edit, aprender de mezclas de DJs e instalar mejoras.

Cada uno corre en su propio proceso, con prioridad baja, y se puede cancelar. La primera línea de la entrada dice qué hacer;
otra línea, o que se cierre la entrada, lo cancela. Cuenta su avance en líneas JSON: progreso, espera y fin.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import threading
from pathlib import Path

from dj_auto import ajustes, canal, config
from dj_auto.ficha import Biblioteca, artista_titulo, genero as genero_de

FAT_MAX = 2**32 - 1    # lo más que puede pesar un archivo en una memoria FAT32


class Fallo(Exception):
    """Algo que la persona puede entender o resolver. `datos` va con el suceso final."""

    def __init__(self, texto: str, **datos):
        super().__init__(texto)
        self.datos = datos


class Cancelado(BaseException):
    """Pasa por encima de los `except Exception`: cada parte limpia lo suyo y nadie lo toma como una canción con error."""


def _gb(b: float) -> str:
    return f"{b / 2**30:.1f} GB".replace(".", ",")


def _cabe(sitio: Path, pesa: float) -> None:
    """Se revisa antes: enterarse a los diez minutos de que no cabía es peor."""
    import psutil

    libre, disco = shutil.disk_usage(sitio).free, sitio.resolve().anchor.lower()
    if pesa > libre:
        raise Fallo(f"No alcanza el espacio en ese disco: hacen falta unos {_gb(pesa)} y hay {_gb(libre)}.")
    tipo = next((d.fstype for d in psutil.disk_partitions(all=True) if d.mountpoint.lower() == disco), "")
    if tipo.upper().startswith("FAT") and pesa > FAT_MAX:
        raise Fallo("Esa memoria no acepta archivos de más de 4 GB (es FAT32). Elige un solo género, la opción más liviana u otro disco.")


def exportar(cfg: dict, decir, archivo: str, genero: str | None = None, capas: str = "24") -> dict:
    from dj_auto import portatil

    destino, base = Path(archivo), config.carpeta(cfg, "biblioteca")
    if destino.resolve().is_relative_to(config.carpeta(cfg, "musica").resolve()):
        raise Fallo("Guárdalo en otro lugar: en la carpeta musica solo va tu música.")
    # Las de carpetas que la persona pidió olvidar no viajan
    fichas = [f for f in ajustes.visibles(Biblioteca(base).lista()) if genero is None or genero_de(f) == genero]
    pesa = sum(p.stat().st_size for f in fichas for p in (base / f["id"] / "capas").glob("*.flac")) * {"24": 1, "16": 0.5}.get(capas, 0)
    _cabe(destino.parent, pesa)
    decir("progreso", n=0, total=len(fichas), cancion="", bytes=pesa)

    def avisar(s: str) -> None:
        if m := re.match(r"(\d+)/(\d+) (.*)", s):
            decir("progreso", n=int(m[1]), total=int(m[2]), cancion=m[3])

    try:
        r = portatil.exportar(cfg, destino, capas=capas, ids={f["id"] for f in fichas}, avisar=avisar)
    except portatil.ErrorBiblioteca as e:
        raise Fallo(str(e)) from None
    return r | {"archivo": str(r["archivo"])}


def importar(cfg: dict, decir, archivo: str) -> dict:
    import zipfile

    from dj_auto import portatil

    n, total = 0, 0
    try:   # solo para la barra; si algo está mal, `importar` lo explica
        with zipfile.ZipFile(archivo) as z:
            total = max(0, int(json.loads(portatil._leer_pequeno(z, portatil.MANIFIESTO, 4 * portatil.PEQUENO))["canciones"]))
    except Exception as e:
        print(f"Sin total: {type(e).__name__}: {e}")
    decir("progreso", n=0, total=total, cancion="")

    def avisar(s: str) -> None:
        nonlocal n
        print(s)
        if m := re.match(r"(nueva|completada|ya estaba|ERROR)\s+(.*)", s):
            n += 1
            decir("progreso", n=n, total=max(n, total), cancion=m[2], entro=m[1] in ("nueva", "completada"))

    try:
        r = portatil.importar(cfg, archivo, avisar=avisar)
    except portatil.ErrorBiblioteca as e:
        raise Fallo(str(e)) from None
    return r | {"sin_musica": len(r["sin_musica"]), "errores": [{"cancion": c, "texto": t} for c, t in r["errores"]]}


def edit(cfg: dict, decir, ritmo: str, canciones: list[str], semilla: int = 1) -> dict:
    """`ritmo`: uno de `con_base.ritmos` o el identificador de una canción."""
    from dj_auto.motor.base_ritmo import ErrorEdit, crear_edit

    salida, listas = None, 0
    nombres = {f["id"]: artista_titulo(Path(f["ruta"]).stem)[1] for f in Biblioteca(config.carpeta(cfg, "biblioteca")).lista()}
    if ritmo in nombres:   # el nombre del archivo lleva títulos y no identificadores
        corto = lambda x: re.sub(r"[^\w-]+", "-", x).strip("-")[:18]
        salida = config.carpeta(cfg, "salidas") / "edits" / ("-".join(corto(nombres.get(x, x)) for x in [ritmo, *canciones]) + f"__s{semilla}.wav")

    def avisar(s: str) -> None:
        nonlocal listas
        print(s)
        if m := re.match(r"\s*(.+): coro de \d+ compases", s):
            listas += 1
            decir("progreso", n=listas, total=len(canciones), etapa="cancion", cancion=m[1])
        elif s.startswith("Base:"):
            decir("progreso", n=0, total=len(canciones), etapa="base", cancion="")
        else:
            decir("sigue")   # aquí se nota si alguien canceló

    try:
        _, r = crear_edit(cfg, ritmo, canciones, semilla=semilla, salida=salida, avisar=avisar)
    except ErrorEdit as e:
        raise Fallo(str(e), descartadas=list(e.descartadas)) from None
    return {"archivos": r["archivos"], "duracion_s": r["duracion_s"], "base": r["base"]["nombre"], "canciones": [c["nombre"] for c in r["canciones"]],
            "descartadas": r["descartadas"], "aviso": r["aviso"]}


def maestros(cfg: dict, decir, archivos: list[str] | None = None) -> dict:
    """Lee mezclas hechas por DJs y aprende de sus cambios. Sin `archivos`, las nuevas de la carpeta `mezclas_dj`."""
    from dj_auto import modelos
    from dj_auto.motor import maestros as m

    if not modelos.estado(cfg)["demucs"]:       # nada se descarga sin que la persona toque su botón
        raise Fallo("Falta la mejora Separar voz e instrumentos. Instálala en Ajustes, Mejoras, e intenta otra vez.")

    def paso(n: int, total: int, nombre: str, etapa: str, hecho: float, de: float) -> None:
        parte = {"abre": 0, "escucha": 0.85 * hecho / max(1, de), "reconoce": 0.85, "mide": 0.87 + 0.13 * hecho / max(1, de)}.get(etapa, 0)
        decir("progreso", n=int(100 * (max(0, n - 1) + parte) / total), total=100, etapa=etapa, cancion=nombre, numero=n, de=total, hecho=hecho, partes=de)

    try:
        r = m.aprender_de(cfg, [Path(a) for a in archivos] if archivos else None, paso=paso)
    except ValueError as e:
        raise Fallo(str(e)) from None
    r["faltan"] = [(nombre, m.tramos_en_palabras(x)) for nombre, x in r["faltan"] if x]
    return r | {"resumen": m.resumen(cfg)}


def mejoras(cfg: dict, decir) -> dict:
    """Qué hay instalado. No descarga nada."""
    from importlib.metadata import PackageNotFoundError, version

    from dj_auto import modelos

    try:
        incluida = "+cu" in version("torch")
    except PackageNotFoundError:
        incluida = False
    e = modelos.estado(cfg)
    return {"estado": e | {"cuda": e["cuda"] or incluida}}


def instalar(cfg: dict, decir, cual: str) -> dict:
    from dj_auto import modelos

    antes = -1

    def paso(hecho: int, total: int) -> None:
        nonlocal antes
        if (p := hecho * 100 // max(1, total)) != antes:
            antes = p
            decir("progreso", n=p, total=100, bytes=hecho, de=total)

    def avisar(s: str) -> None:
        print(s)
        if s not in modelos.AVISOS.values():   # ese ya se leyó antes de tocar el botón
            decir("detalle", texto=s)

    try:
        if cual == "demucs":
            modelos.asegurar_demucs(config.carpeta(cfg, "modelos"), avisar, paso)
        elif cual == "songformer":
            modelos.instalar_songformer(cfg, avisar, paso)
        elif cual == "cuda":
            modelos.instalar_cuda(avisar)
        else:
            raise Fallo(f"No conozco esa mejora: {cual}")
    except modelos.ErrorDescarga as e:
        raise Fallo(str(e)) from None
    return {"cual": cual}


TRABAJOS = {f.__name__: f for f in (exportar, importar, edit, maestros, mejoras, instalar)}
PESADOS = "edit", "maestros"      # usan los modelos: esperan a que haya memoria y no ocupan todos los núcleos


def correr(padre: int | None = None) -> None:
    import psutil

    entrada, salida = canal.abrir("tareas")
    canal.atar_hijos()
    emitir = canal.Canal(salida, lambda: os._exit(0))
    cfg, pedido = config.cargar(), json.loads(entrada.readline() or '{"orden": ""}')
    orden, cancelado, listo = pedido.pop("orden"), threading.Event(), threading.Event()

    def cancelar() -> None:
        """Quien espere a pip o a FFmpeg despierta al cerrarse; los demás se enteran en su próximo aviso y limpian lo suyo."""
        if listo.is_set() or cancelado.is_set():
            return
        cancelado.set()
        print(f"Cancelado: {orden}")
        for h in psutil.Process().children(recursive=True):
            try:
                h.kill()
            except psutil.Error:
                pass
        # Un edit no deja nada a medias: no hace falta esperar a que termine su cuenta
        if not listo.wait(1 if orden == "edit" else cfg["app"]["cancelar_s"]):
            emitir("fin", motivo="cancelado")
            emitir.vaciar()
            os._exit(4)

    def decir(evento: str, **datos) -> None:
        if cancelado.is_set():
            raise Cancelado
        emitir(evento, **datos)

    threading.Thread(target=lambda: (entrada.readline(), cancelar()), name="cancelar", daemon=True).start()
    if padre:
        canal.seguir_a(padre, cancelar)
    try:
        ajustes.aplicar(cfg)
        from dj_auto.app.agregar import Memoria, ceder_el_paso

        ceder_el_paso(cfg, con_torch=orden in PESADOS)
        if hasattr(psutil, "IOPRIO_LOW"):   # copiar gigas tampoco le quita el disco a la música
            psutil.Process().ionice(psutil.IOPRIO_LOW)
        if orden in PESADOS:
            Memoria(cfg, emitir).esperar()
        fin = {"motivo": "listo"} | TRABAJOS[orden](cfg, decir, **pedido)
    except Fallo as e:
        fin = {"motivo": "fallo", "texto": str(e)} | e.datos
    except Cancelado:
        fin = {"motivo": "cancelado"}
    except Exception as e:
        import traceback

        traceback.print_exc()
        lleno = isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EFBIG)
        fin = {"motivo": "fallo", "texto": "El disco se llenó o no acepta un archivo tan grande."} if lleno else {"motivo": "error", "texto": f"{type(e).__name__}: {e}"}
    listo.set()
    emitir("fin", **(fin if not cancelado.is_set() or fin["motivo"] == "listo" else {"motivo": "cancelado"}))
    emitir.vaciar(5)
    os._exit(0)


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--padre", type=int)
    correr(p.parse_args().padre)
