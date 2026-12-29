"""Lo que lee la gente: sin términos de DJ y diciendo siempre qué pasa ahora."""

from __future__ import annotations

import os
import re
from functools import lru_cache

from dj_auto.ficha import artista_titulo, plano

TECNICAS = {
    "eco y salida": "la que sonaba se va con un eco",
    "loop que se acorta": "un pedazo que se repite cada vez más corto",
    "cambio de bajo": "suenan juntas y cambia el bajo",
    "voz sobre ritmo": "la voz de una sobre el ritmo de la otra",
    "inventada": "una mezcla inventada para esta pareja",
    "caída en el uno": "la que entra cae justo en el golpe fuerte",
    "fusión por pistas": "sus instrumentos se relevan uno por uno",
    "relevo de bases": "un ritmo le pasa el turno al otro",
    "fusión con la voz de A": "la que se va canta sobre los instrumentos de la que entra",
}
RITMOS = {
    "tranquilo": ("Tranquilo", "Cada canción suena casi completa"),
    "normal": ("Normal", "Suena lo mejor de cada canción y cambia"),
    "rapido": ("Rápido", "Cambia seguido, para mantener la pista llena"),
}
PERFILES = {
    "auto": "Automático (recomendado)",
    "potente": "Potente: con tarjeta de video grande",
    "medio": "Medio: con tarjeta de video chica",
    "basico": "Básico: sin tarjeta de video",
}


APARATO = "el aparato de Windows" if os.name == "nt" else "el aparato del sistema"


def reloj(s: float) -> str:
    s = max(0, int(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def cuanto(s: float) -> str:
    """Un tiempo largo, sin falsa precisión."""
    m = round(s / 60)
    return "menos de 1 minuto" if m < 1 else f"unos {m} min" if m < 90 else f"unas {round(s / 3600)} horas"


# Lo que YouTube agrega a un nombre y no es la canción
_ADORNO = (r"(?:(?:video|v[ií]deo|audio|clip|videoclip|lyrics?|letra|visualizer|music|musical|official|oficial|hd|hq|4k|full|en|con|with|\d{3,4}p)\b[\s.,|/·-]*)")
_COLA = re.compile(rf"(?:^|[\s|/·-]+)(?=(?:\S+\s+)*?(?:v[ií]deo|audio|clip|videoclip|lyrics?|letra|visualizer|official|oficial|hd|hq|4k)\b){_ADORNO}+$", re.I)
_PARENTESIS = re.compile(r"\s*[(\[]([^)\]]*)[)\]]\s*$")
_IMPORTA = re.compile(r"\b(re?mix|mix|en vivo|live|versi[oó]n|version|ac[uú]stic[oa]?|acoustic|cover|edit|extended|feat|ft|con|instrumental|karaoke|vol)\b", re.I)


@lru_cache(maxsize=8192)
def limpio(titulo: str) -> str:
    """Un título como se diría en voz alta: sin "VIDEO OFICIAL" ni el canal que lo subió. Solo para mostrar: el nombre guardado no cambia."""
    s = re.split(r"\s+[|｜]\s+", titulo.strip())[0]
    r = _COLA.sub("", s).strip(" -|·,")
    adorno = r != s
    while r and adorno and (m := _PARENTESIS.search(r)) and not _IMPORTA.search(m[1]) and r[: m.start()].strip():
        r = r[: m.start()].strip()
    return r or titulo


@lru_cache(maxsize=4096)
def titulos(nombre: str) -> tuple[str, str]:
    """Artista y título para mostrar."""
    artista, titulo = artista_titulo(nombre)
    if artista and " - " in titulo:       # "ROSSY WAR - ROSSY WAR, ADA CHURA - CURANDERO": el canal y después el artista, que lo repite
        otro, resto = titulo.split(" - ", 1)
        junto = lambda x: plano(x).replace(" ", "")
        if junto(otro).startswith(junto(artista)) and resto.strip():
            artista, titulo = otro.strip(), resto
    return artista, limpio(titulo)


def corto(nombre: str) -> str:
    return titulos(nombre)[1]


def entero(nombre: str) -> str:
    return " - ".join(s for s in titulos(nombre) if s)


def peso(b: float) -> str:
    return f"{b / 2**30:.1f} GB".replace(".", ",") if b >= 2**30 else f"{max(1, round(b / 2**20))} MB"


# Por qué una canción no entró en un edit: lo que mide el motor, dicho para cualquiera
DESCARTES = (
    (r"va a [\d.]+ BPM|cambiarle el tempo", "va a otra velocidad y habría que estirarla demasiado"),
    (r"ritmo no se detectó|medir su ritmo", "no pude seguir su ritmo con seguridad"),
    (r"cuenta del compás", "su ritmo cambia justo en el coro"),
    (r"frases completas", "su coro no empieza y termina con frases enteras: quedaría una voz cortada"),
    (r"encontró un coro", "no le encontré un coro"),
    (r"golpes quedan a", "sus golpes no caen junto con los de la base"),
)


def descarte(motivo: str) -> str:
    """El mismo motivo puede venir varias veces con otros números: se dice una sola."""
    partes = [next((claro for busca, claro in DESCARTES if re.search(busca, x)), x) for x in motivo.split("; ")]
    return "; ".join(dict.fromkeys(partes))


def falla_edit(texto: str) -> str:
    if texto.startswith("Ninguna versión"):
        return "Probé varias versiones y en todas algo quedaba mal. Prueba con otras canciones o con otro ritmo."
    if "hacen falta 2" in texto:
        return "No alcanzan las canciones: hacen falta al menos 2 que vayan bien con ese ritmo."
    return texto


def tecnica(nombre: str) -> str:
    return TECNICAS.get(nombre, nombre)


def _no_mezcla(d):
    if d.get("igual"):
        return f"Ni así se puede: {corto(d['pedido'])} no tiene por dónde entrar después de {corto(d['cancion'])}. Lo intentaré con la próxima canción."
    if d.get("intentos", 1) > 1:
        return f"{corto(d['pedido'])} tampoco se puede mezclar bien con {corto(d['cancion'])}. Si no eliges nada, lo intentaré con la próxima canción."
    return f"{corto(d['pedido'])} no se puede mezclar bien con {corto(d['cancion'])}. Si no eliges nada, lo intentaré con la próxima canción."


def _no_combina(d):
    gusto = "no te gustó ninguno" if not d["buenas"] else f"solo te {'gustó' if d['buenas'] == 1 else 'gustaron'} {d['buenas']}"
    return f"{corto(d['pedido'])} puede sonar mal: de {d['total']} cambios entre {d['sale']} y {d['entra']} {gusto}. Si no eliges nada, busco la mejor forma de ponerla."


def _no_van(d):
    return f"Dijiste que {corto(d['pedido'])} no va con {corto(d['cancion'])}. Si no eliges nada, busco la mejor forma de ponerla."


def _tempo_lejos(d):
    return f"{corto(d['pedido'])} va a {d['a']} BPM y lo que suena, a {d['de']}: el cambio se va a notar. Si no eliges nada, busco la mejor forma de ponerla."


def breve(d: dict) -> str:
    """La misma pregunta para cuando hay poco espacio."""
    if d.get("codigo") == "tempo_lejos":
        return f"{corto(d['pedido'])} va a otra velocidad."
    return f"{corto(d['pedido'])} {'puede sonar mal' if d.get('codigo') == 'no_combina' else 'no combina'} ahora."


def opciones(d: dict) -> list[tuple[str, str, dict]]:
    """Qué puede hacer la persona con un pedido que no combina: (botón, orden para el motor, datos)."""
    if d.get("codigo") not in ("no_mezcla", "no_combina", "no_van", "tempo_lejos") or not d.get("n"):
        return []
    r = [(f"Primero {corto(d['recomendada'])}", "antes", {"n": d["n"], "id": d["recomendada_id"]})] if d.get("recomendada") else []
    return r + [("Ponerla igual", "igual", {"n": d["n"]})] * (not d.get("igual")) + [("Seguir sin el pedido", "quitar", {"n": d["n"]})]


FRASES = {
    ("advertencia", "no_mezcla"): _no_mezcla,
    ("advertencia", "no_combina"): _no_combina,
    ("advertencia", "no_van"): _no_van,
    ("advertencia", "tempo_lejos"): _tempo_lejos,
    ("advertencia", "no_existe"): lambda d: f"No encuentro \"{d['pedido']}\". Búscala en la lista de canciones.",
    ("advertencia", "varias"): lambda d: f"Hay {d['cuantas']} canciones con \"{d['pedido']}\". Elige una en la lista.",
    ("advertencia", "sin_preparar"): lambda d: f"{entero(d['pedido'])} todavía se está preparando. Podrás pedirla cuando termine.",
    ("advertencia", "muy_corta"): lambda d: f"{entero(d['pedido'])} es muy corta para mezclarla.",
    ("advertencia", "nada_suena"): lambda d: "Primero toca Empezar. Después podrás pedir canciones.",
    ("advertencia", "no_empieza"): lambda d: f"No se pudo empezar con {entero(d['pedido'])}. Elige otro género o canción.",
    ("advertencia", "ya_viene"): lambda d: f"{entero(d['pedido'])} ya está por entrar: no hay tiempo de quitarla.",
    ("advertencia", "calculo"): lambda d: "Falló un cálculo. La música sigue y lo intento otra vez.",
    ("advertencia", "sin_transicion"): lambda d: "Esa mezcla todavía no termina.",
    ("advertencia", "sin_aparato"): lambda d: "Se fue el aparato de sonido. La música espera y sigue sola cuando vuelva. También puedes elegir otro en Ajustes.",
    ("advertencia", "aparato"): lambda d: f"No se pudo usar {d['pedido'] or 'ese aparato'}. Sigue sonando por el anterior.",
    ("aviso", "pedido"): lambda d: f"Anotado: {entero(d['pedido'])}." + (" Va a otra velocidad: puede tardar o no combinar." if d.get("otro_tempo") else " Entra apenas haya un buen momento."),
    ("aviso", "ya_pedido"): lambda d: f"{entero(d['pedido'])} ya está en la lista de pedidos.",
    ("aviso", "ya_suena"): lambda d: f"{entero(d['pedido'])} ya está sonando.",
    ("aviso", "ya_viene"): lambda d: f"{entero(d['pedido'])} ya viene en camino.",
    ("aviso", "sin_salto"): lambda d: "No hay un buen cambio más pronto. Se mezclará en el momento previsto.",
    ("aviso", "rescate"): lambda d: f"{entero(d['cancion'])} no se deja mezclar a ritmo: se apagará poco a poco mientras entra {entero(d['pedido'])}.",
    ("aviso", "sigue"): lambda d: f"Aún busco un buen cambio. {entero(d['cancion'])} sigue sonando.",
    ("aviso", "aparato"): lambda d: f"El sonido sale por {d['pedido'] or APARATO}.",
    ("aviso", "preparando"): lambda d: "Ya se está preparando la primera canción.",
    ("aviso", "no_van"): lambda d: f"Anotado: {entero(d['cancion'])} y {entero(d['pedido'])} no van juntas. Si cambias de idea, está en Lo que aprendió.",
    ("aviso", "guardada"): lambda d: f"Guardada: {entero(d['cancion'])} → {entero(d['pedido'])}. La repetiré igual.",
    ("aviso", "ya_guardada"): lambda d: "Esa mezcla ya está guardada.",
    ("advertencia", "no_guardable"): lambda d: "Esa mezcla ya no se puede guardar: solo las últimas. Guárdala cuando vuelva a salir.",
    ("advertencia", "no_guardada"): lambda d: "No se pudo guardar la mezcla. Revisa que haya espacio en el disco.",
    ("advertencia", "no_entrena"): lambda d: "No se pudo armar una mezcla para entrenar. Hacen falta al menos 2 canciones listas.",
    ("error", "sin_sonido"): lambda d: "No se pudo usar el aparato de sonido. Revísalo en Ajustes y vuelve a empezar.",
    ("error", "motor"): lambda d: "El motor no pudo prepararse. El detalle quedó en registros/motor.log.",
    ("error", "orden"): lambda d: "Eso no se pudo hacer. La música no se detiene.",
}


def frase(suceso: dict) -> str | None:
    """El texto de un aviso, o None si no hace falta mostrarlo."""
    como = FRASES.get((suceso["evento"], suceso.get("codigo")))
    return como(suceso) if como else None
