"""El motor en su propio proceso. La ventana le manda órdenes por stdin y recibe sucesos por stdout, una línea JSON cada uno.

Órdenes: {"orden": "empezar", "inicio": "Cumbia"}. Están en `Servicio`, un método `al_...` por cada una.
Sucesos: {"evento": "estado", ...} cada `estado_ms`, y aviso, advertencia, error, biblioteca, aprendido, aparatos, voto, onda y adios.
Si la ventana se traba, la música sigue; si desaparece, este proceso baja el volumen y termina.
"""

from __future__ import annotations

import faulthandler
import json
import os
import subprocess
import sys
import threading
import time

import numpy as np

from dj_auto import ajustes, canal, config
from dj_auto.analisis import correccion
from dj_auto.ficha import Biblioteca, artista_titulo, genero, muy_corta, plano, sirve, utiles
from dj_auto.motor.ondas import Ondas


SUENA = "sonando", "entrenando"


def titulo(nombre: str) -> str:
    """Para leer: "Avicii - Wake Me Up"."""
    return " - ".join(x for x in artista_titulo(nombre) if x)


def lista(cfg: dict, base=None) -> list[dict]:
    """La biblioteca como la ve la ventana. `lista` es falso si a la canción le falta separar los instrumentos."""
    base, r = base or config.carpeta(cfg, "biblioteca"), []
    for f in ajustes.visibles(Biblioteca(base).lista()):
        nombre = os.path.splitext(f["ruta"].rsplit("/", 1)[-1])[0]
        artista, t = artista_titulo(nombre)
        r.append({"id": f["id"], "nombre": nombre, "artista": artista, "titulo": t, "genero": genero(f), "duracion": round(f["duracion"], 1),
                  "lista": sirve(base / f["id"]) and not muy_corta(cfg, f), "corta": muy_corta(cfg, f)})
    return r


class Servicio:
    def __init__(self, cfg: dict, emitir, crear_dj, crear_salida, crear_uniones=None):
        """`crear_dj()` devuelve un DJ nuevo, `crear_salida(ajustes, volumen)` abre el sonido y `crear_uniones(fichas, seguir)` arma uniones para entrenar."""
        self.cfg, self.emitir, self.crear_dj, self.crear_salida, self.crear_uniones = cfg, emitir, crear_dj, crear_salida, crear_uniones
        self.app = cfg["app"]
        self.vivo = None
        self.fase = "cargando"      # cargando, listo, preparando, sonando, entrenando o terminando
        self.volumen_, self.pausa = 0.8, False
        self.sesion = 0             # cambia al parar: así una preparación larga sabe que ya no hace falta
        self.candado = threading.Lock()
        self.fin, self.cierre = threading.Event(), threading.Lock()
        self.canciones: list[dict] = []
        self.ondas = Ondas(emitir, self._carpeta, self._unos, lambda: self.fase in ("cargando", "listo"))
        self.latido = threading.Thread(target=self._latir, name="estado", daemon=True)
        self.latido.start()

    # Entrada

    def leer(self, lineas) -> None:
        for linea in lineas:
            if linea.strip():
                self.atender(linea)
            if self.fin.is_set():
                return
        self.al_cerrar()   # la ventana cerró la entrada

    def atender(self, linea: str) -> None:
        """Una orden mala se avisa y no detiene nada."""
        try:
            datos = json.loads(linea)
            orden = datos.pop("orden")
            como = getattr(self, f"al_{orden}", None)
            if como is None:
                raise ValueError(f"orden desconocida: {orden}")
            como(**datos)
        except Exception as x:
            print(f"Orden con error {linea.strip()[:200]}: {type(x).__name__}: {x}")
            self.emitir("error", codigo="orden", texto=f"{type(x).__name__}: {x}")

    # Órdenes

    def al_biblioteca(self) -> None:
        self.canciones = lista(self.cfg)
        self.emitir("biblioteca", canciones=self.canciones)
        self.ondas.adelantar([c["id"] for c in self.canciones if c["lista"]])

    def al_recargar(self) -> None:
        """Hay canciones nuevas: se muestran y entran en juego sin parar la música."""
        self.al_biblioteca()
        if self.vivo and self.fase == "sonando":
            self.vivo.biblioteca(self._listas(Biblioteca(config.carpeta(self.cfg, "biblioteca")).todas()))

    def _listas(self, fichas: list[dict]) -> list[dict]:
        """Solo las terminadas: separar una canción en plena fiesta atrasaría todo."""
        base = config.carpeta(self.cfg, "biblioteca")
        return utiles(self.cfg, [f for f in ajustes.visibles(fichas) if sirve(base / f["id"])])

    def al_empezar(self, inicio: str, ritmo: str | None = None) -> None:
        if self.fase == "sonando":
            return self.al_pedir(texto=inicio)
        if self.fase == "entrenando":
            self.al_parar(0.5)
        with self.candado:
            if self.fase == "preparando":
                return self.emitir("aviso", codigo="preparando")
            self.fase, self.pausa = "preparando", False
            self.sesion += 1
        if ritmo:
            self.al_ritmo(ritmo)
        threading.Thread(target=self._empezar, args=(inicio, self.sesion, self.vivo), name="empezar", daemon=True).start()

    def _empezar(self, inicio: str, sesion: int, anterior) -> None:
        from dj_auto.motor.vivo import AJUSTES, Vivo

        salida, codigo = None, "motor"
        try:
            if anterior:   # la sesión de antes puede estar terminando su último cálculo
                anterior.toca.join(30)
                anterior.calcula.join(30)
            dj = self.crear_dj()
            if hasattr(dj.bib, "cfg"):
                dj.bib.fichas = self._listas(dj.bib.fichas)
            codigo = "no_empieza"
            vivo = Vivo(dj, None, print, self._suceso)
            vivo.ajustes |= {k: self.app[k] for k in ("latencia_s", "respuesta_s", "rampa_s", "proximas") if k in self.app}
            vivo.preparar(inicio)
            codigo = "sin_sonido"
            if sesion != self.sesion:   # la persona se arrepintió mientras cargaba
                return
            vivo.salida = salida = self.crear_salida(vivo.ajustes | {"salida": (self.cfg["dj"].get("vivo") or {}).get("salida")}, self.volumen_)
            with self.candado:
                vivo.arrancar()
                self.vivo, sigue = vivo, sesion == self.sesion
                self.fase = "sonando" if sigue else self.fase
            if not sigue:
                vivo.salir(0)
            threading.Thread(target=self._acompanar, args=(vivo, salida), name="acompanar", daemon=True).start()
        except Exception as x:
            print(f"No se pudo empezar con {inicio}: {type(x).__name__}: {x}")
            if salida:
                salida.apagar(0)
                salida.cerrar()
            if sesion == self.sesion:
                self.fase = "listo"
                self.emitir("advertencia" if codigo == "no_empieza" else "error", codigo=codigo, pedido=self._nombre(inicio), texto=str(x))

    def al_entrenar(self) -> None:
        """Solo las uniones, para votarlas rápido."""
        with self.candado:
            if self.fase not in ("listo", "cargando"):
                return self.emitir("aviso", codigo="preparando")
            self.fase, self.pausa = "preparando", False
            self.sesion += 1
        threading.Thread(target=self._entrenar, args=(self.sesion, self.vivo), name="entrenar", daemon=True).start()

    def _entrenar(self, sesion: int, anterior) -> None:
        from dj_auto.motor.practica import Practica
        from dj_auto.motor.salida import AJUSTES

        salida, codigo = None, "no_entrena"
        try:
            if anterior:
                anterior.toca.join(30)
                anterior.calcula.join(30)
            fichas = self._listas(Biblioteca(config.carpeta(self.cfg, "biblioteca")).todas())
            if len(fichas) < 2:
                raise ValueError("hacen falta al menos 2 canciones listas")
            puestos = AJUSTES | {k: self.app[k] for k in ("latencia_s", "respuesta_s", "rampa_s") if k in self.app} | {"salida": (self.cfg["dj"].get("vivo") or {}).get("salida")}
            codigo = "sin_sonido"
            salida = self.crear_salida(puestos, self.volumen_)
            vivo = Practica(self.cfg, lambda seguir: self.crear_uniones(fichas, seguir), salida, print, self._suceso)
            with self.candado:
                vivo.arrancar()
                self.vivo, sigue = vivo, sesion == self.sesion
                self.fase = "entrenando" if sigue else self.fase
            if not sigue:
                vivo.salir(0)
            threading.Thread(target=self._acompanar, args=(vivo, salida), name="acompanar", daemon=True).start()
        except Exception as x:
            print(f"No se pudo entrenar: {type(x).__name__}: {x}")
            if salida:
                salida.apagar(0)
                salida.cerrar()
            if sesion == self.sesion:
                self.fase = "listo"
                self.emitir("error" if codigo == "sin_sonido" else "advertencia", codigo=codigo, texto=str(x))

    def al_repetir(self) -> None:
        if self.fase == "entrenando":
            self.vivo.repetir()
            self._pausar(False)

    def _acompanar(self, vivo, salida) -> None:
        vivo.toca.join()
        peor = getattr(salida, "peor_s", None)
        print(f"Sesión terminada: el sonido se quedó sin datos {salida.cortes} veces" + (f"; peor atraso {1000 * peor:.0f} ms" if peor is not None else ""))
        with self.candado:
            if self.vivo is vivo and self.fase in ("sonando", "terminando"):
                self.fase = "listo"
        self.emitir("aviso", codigo="paro", cortes=salida.cortes, canciones=len(vivo.pasos) + 1)

    def _suceso(self, tipo: str, **datos) -> None:
        for k in ("pedido", "cancion", "a", "b", "recomendada"):
            if isinstance(datos.get(k), str):
                datos[k] = titulo(datos[k])
        self.emitir(tipo, **datos)

    def _nombre(self, texto: str) -> str:
        c = next((c for c in self.canciones if c["id"] == texto), None)
        return titulo(c["nombre"]) if c else texto

    def _resolver(self, texto: str) -> tuple[str, str] | None:
        """De lo escrito por alguien a (lo que entiende el DJ, nombre para leer). Un género, un identificador o parte de un nombre."""
        t = plano(texto)
        self.canciones = self.canciones or lista(self.cfg)
        for g in {c["genero"] for c in self.canciones}:
            if t and plano(g) == t:
                return g, g
        hay = [c for c in self.canciones if c["id"] == texto] or [c for c in self.canciones if t and all(p in plano(c["nombre"]) for p in t.split())]
        if len(hay) == 1:
            if not hay[0]["lista"]:
                self.emitir("advertencia", codigo="muy_corta" if hay[0].get("corta") else "sin_preparar", pedido=titulo(hay[0]["nombre"]))
                return None
            return hay[0]["id"], titulo(hay[0]["nombre"])
        self.emitir("advertencia", codigo="varias" if hay else "no_existe", pedido=texto, opciones=[titulo(c["nombre"]) for c in hay[:5]], cuantas=len(hay))
        return None

    def al_pedir(self, texto: str = "", id: str = "") -> None:
        if self.fase != "sonando":
            return self.emitir("advertencia", codigo="nada_suena", pedido=self._nombre(id or texto))
        r = self._resolver(id or texto)
        if r:
            self.vivo.pedir(*r)

    def al_quitar(self, n: int) -> None:
        if self.vivo:
            self.vivo.quitar(n)

    def al_igual(self, n: int) -> None:
        """La persona ya sabe que no combina y la quiere de todos modos."""
        if self.fase == "sonando":
            self.vivo.igual(n)

    def al_antes(self, n: int, id: str) -> None:
        """Primero la recomendada; el pedido `n` va después."""
        if self.fase == "sonando":
            self.vivo.antes(n, id, self._nombre(id))

    def al_siguiente(self) -> None:
        if self.fase in SUENA:
            self.vivo.siguiente()
            if self.fase == "entrenando":
                self._pausar(False)

    def al_votar(self, numero: int, buena: bool, comentario: str = "", muy: bool = False) -> None:
        if self.vivo:
            self.vivo.calificar(buena, numero, comentario, muy)
            if self.fase == "entrenando" and self.pausa and self.vivo.saltar:
                self._pausar(False)     # el voto pasa a la siguiente

    def al_guardar(self, numero: int) -> None:
        """Escribir el audio tarda un poco: aparte, para que las demás órdenes sigan entrando."""
        if self.vivo:
            threading.Thread(target=self._guardar, args=(self.vivo, numero), name="guardar", daemon=True).start()

    def _guardar(self, vivo, numero: int) -> None:
        try:
            vivo.guardar(numero)
        except OSError as x:
            print(f"No se pudo guardar la mezcla: {x}")
            self.emitir("advertencia", codigo="no_guardada", texto=str(x))
        self.al_guardadas()

    def al_no_van(self, numero: int) -> None:
        """Esas dos canciones no van juntas: no se vuelven a juntar solas."""
        if self.vivo:
            self.vivo.no_van(numero)
            if self.fase == "entrenando" and self.pausa and self.vivo.saltar:
                self._pausar(False)
            self.al_parejas()

    def al_parejas(self) -> None:
        from dj_auto.motor import parejas

        self.emitir("parejas", lista=[{"ids": x["ids"], "a": titulo(x["a"]), "b": titulo(x["b"])} for x in reversed(parejas.leer(self.cfg).values())])

    def al_si_van(self, ids: list[str]) -> None:
        """Cambió de idea: pueden volver a sonar juntas."""
        from dj_auto.motor import parejas

        parejas.quitar(self.cfg, ids)
        self.al_parejas()

    def al_guardadas(self) -> None:
        from dj_auto.motor import guardadas

        self.emitir("guardadas", lista=[{"clave": x["clave"], "a": titulo(x["a"]), "b": titulo(x["b"]), "tecnica": x["tecnica"], "fecha": x["fecha"][:10]} for x in reversed(guardadas.leer(self.cfg))])

    def al_olvidar(self, clave: str) -> None:
        from dj_auto.motor import guardadas

        guardadas.quitar(self.cfg, clave)
        self.al_guardadas()

    def al_volumen(self, valor: float) -> None:
        self.volumen_ = min(1.0, max(0.0, float(valor)))
        if self.vivo:
            self.vivo.volumen(self.volumen_)

    def al_pausa(self) -> None:
        self._pausar(True)

    def al_seguir(self) -> None:
        self._pausar(False)

    def _pausar(self, si: bool) -> None:
        if self.fase in SUENA:
            self.pausa = si
            self.vivo.pausar(si)

    def al_ritmo(self, nombre: str) -> None:
        if nombre not in self.cfg["dj"]["ritmos"]:
            raise ValueError(f"ritmo desconocido: {nombre}")
        self.cfg["dj"]["ritmo"] = nombre
        if self.vivo and self.fase == "sonando":
            self.vivo.ritmo(nombre)

    def al_aparatos(self) -> None:
        threading.Thread(target=self._aparatos, daemon=True).start()

    def _aparatos(self) -> None:
        """En un proceso corto: la lista de esta sesión no ve lo que se conectó después de abrir el sonido."""
        lista_ = []
        try:
            r = subprocess.run([canal.python(), "-X", "utf8", "-c", "import json; from dj_auto.motor.salida import aparatos; print(json.dumps(aparatos()))"],
                               capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            lista_ = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as x:
            print(f"No se pudo ver los aparatos de sonido: {x}")
        self.emitir("aparatos", lista=lista_, elegido=(self.cfg["dj"].get("vivo") or {}).get("salida"))

    def al_salida(self, aparato: str | None = None) -> None:
        """Abrir un aparato puede tardar segundos: aparte, para que la pausa y el volumen sigan respondiendo."""
        threading.Thread(target=self._salida, args=(aparato,), name="aparato", daemon=True).start()

    def _salida(self, aparato: str | None) -> None:
        self.cfg["dj"]["vivo"] = (self.cfg["dj"].get("vivo") or {}) | {"salida": aparato}
        if self.vivo and self.fase in SUENA:
            try:
                self.vivo.salida.cambiar(aparato)
            except Exception as x:
                print(f"No se pudo usar {aparato}: {x}")
                return self.emitir("advertencia", codigo="aparato", pedido=aparato or "")
        self.emitir("aviso", codigo="aparato", pedido=aparato or "")

    def al_aprendido(self) -> None:
        from dj_auto.motor import aprender, estilos, gusto, maestros

        votos = gusto.votos(self.cfg)
        _, examen = aprender.modelo(self.cfg)
        buenas, malas = aprender.familia(self.cfg)
        self.emitir("aprendido", votos=sum(map(len, votos.values())), de_base=aprender.de_base(self.cfg), buenas=sum(map(sum, votos.values())),
                    tecnicas=sorted(({"nombre": t, "buenas": sum(v), "total": len(v)} for t, v in votos.items()), key=lambda x: (-x["buenas"] / x["total"], -x["total"])),
                    generos=estilos.malas(self.cfg), recetas_buenas=len(buenas), recetas_malas=len(malas), influencia=examen.get("confianza", 0.0),
                    acierto=examen.get("acierto_modelo"), acierto_simple=examen.get("acierto_promedio"), probados=examen.get("probados", 0), maestros=maestros.contar(self.cfg))

    def al_onda(self, id: str) -> None:
        """La onda de una canción, para dibujarla. Llega después: se calcula en su propio hilo."""
        self.ondas.pedir(str(id))

    def _carpeta(self, id: str):
        """Solo canciones de la lista: el identificador viene de afuera."""
        return config.carpeta(self.cfg, "biblioteca") / id if any(c["id"] == id for c in self.canciones) else None

    def _unos(self, id: str) -> list[float]:
        f = Biblioteca(config.carpeta(self.cfg, "biblioteca")).leer(id)
        t, u = correccion.aplicar(f["tiempos"], f["unos"], f["correcciones"], self.cfg["beats"]["tiempos_por_compas"], f["duracion"])
        return t[u].tolist()

    def al_estado(self) -> None:
        self.emitir("estado", **self._estado())

    def al_parar(self, segundos: float | None = None) -> None:
        with self.candado:
            self.sesion += 1
            if self.fase == "preparando":
                self.fase = "listo"
            if self.fase not in SUENA:
                return
            self.fase, self.pausa = "terminando", False
        self.vivo.salir(segundos)

    def al_cerrar(self) -> None:
        """Baja el volumen y termina. Si lo piden dos a la vez, el segundo espera a que el primero acabe."""
        with self.cierre:
            if self.fin.is_set():
                return
            self.fin.set()
            self.ondas.cerrar()
            self.al_parar(self.app["cierre_suave_s"])
            if self.vivo:
                self.vivo.toca.join(self.app["cierre_max_s"])
            self.emitir("adios")

    # Estado

    def _estado(self) -> dict:
        r = {"fase": self.fase, "pausa": self.pausa, "volumen": round(self.volumen_, 3), "ritmo": self.cfg["dj"].get("ritmo")}
        if self.vivo and self.fase in (*SUENA, "terminando"):
            r |= self.vivo.estado()
        return r

    def _latir(self) -> None:
        falta = False
        while not self.fin.is_set():
            try:
                antes, falta = falta, self.fase in SUENA and getattr(getattr(self.vivo, "salida", None), "sin_aparato", False)
                if falta and not antes:
                    self.emitir("advertencia", codigo="sin_aparato")
                self.emitir("estado", **self._estado())
            except Exception as x:   # un estado que falla no detiene los siguientes
                print(f"Estado con error: {type(x).__name__}: {x}")
            self.fin.wait(self.app["estado_ms"] / 1000 * (1 if self.fase in (*SUENA, "terminando", "preparando") else 3))


def correr(muda: bool = False, padre: int | None = None) -> None:
    entrada, salida = canal.abrir("motor")
    canal.atar_hijos()
    cfg = config.cargar()
    puestos = ajustes.aplicar(cfg)
    from dj_auto.motor.aprender import empezar_con_base

    empezar_con_base(cfg)
    listo, detector, una_vez = threading.Event(), [], threading.Lock()

    def terminar(motivo: str):
        """Salida final. El reloj de `faulthandler` no depende de Python: corta aunque algo se haya quedado pegado."""
        print(f"Fin: {motivo}")
        una_vez.acquire()   # el segundo que llegue espera aquí a que el primero cierre todo
        faulthandler.dump_traceback_later(cfg["app"]["cierre_max_s"] + 1, exit=True)
        servicio.al_cerrar()
        emitir.vaciar()
        os._exit(0)   # puede quedar un cálculo a medias que ya no le sirve a nadie

    def crear_dj():
        listo.wait()
        if not detector:
            raise RuntimeError("no se pudo cargar el motor; mira registros/motor.log")
        from dj_auto.motor.dj import DJ

        return DJ(cfg, *detector, int(time.time()), print)

    def crear_salida(ajustes_salida, volumen):
        from dj_auto.motor.salida import Aparte

        return Aparte(ajustes_salida, volumen, muda, padre)

    def crear_uniones(fichas, seguir):
        listo.wait()
        if not detector:
            raise RuntimeError("no se pudo cargar el motor; mira registros/motor.log")
        from dj_auto.motor import entrenar

        return entrenar.uniones(cfg, *detector, np.random.default_rng(), fichas=fichas, seguir=seguir)

    emitir = canal.Canal(salida, lambda: threading.Thread(target=terminar, args=("la ventana dejó de leer",)).start())
    servicio = Servicio(cfg, emitir, crear_dj, crear_salida, crear_uniones)
    servicio.volumen_ = puestos["volumen"] / 100
    if padre:
        canal.seguir_a(padre, lambda: terminar("la ventana ya no existe"))
    servicio.al_biblioteca()

    def calentar():
        """Lo lento se carga mientras la persona elige la música."""
        try:
            from dj_auto.analisis.beats import DetectorBeats
            from dj_auto.modelos import asegurar_beats
            from dj_auto.motor import vivo  # noqa: F401

            asegurar_beats(config.carpeta(cfg, "modelos"))

            t0, perfil = time.perf_counter(), config.elegir_perfil(cfg)
            config.limitar_equipo(perfil)
            detector.extend((perfil, DetectorBeats(perfil, config.carpeta(cfg, "modelos"), cfg["beats"])))
            print(f"Perfil {perfil.nombre} listo en {time.perf_counter() - t0:.1f} s")
            emitir("listo", perfil=perfil.nombre, tarjeta=perfil.dispositivo != "cpu")
        except Exception as x:
            import traceback

            traceback.print_exc()
            emitir("error", codigo="motor", texto=f"{type(x).__name__}: {x}")
        listo.set()
        with servicio.candado:
            servicio.fase = "listo" if servicio.fase == "cargando" else servicio.fase

    threading.Thread(target=calentar, name="calentar", daemon=True).start()
    servicio.leer(entrada)
    terminar("la ventana cerró la entrada")


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--muda", action="store_true", help="sin sonido, para ensayar")
    p.add_argument("--padre", type=int, help="proceso de la ventana: si termina, este también")
    a = p.parse_args()
    correr(a.muda, a.padre)
