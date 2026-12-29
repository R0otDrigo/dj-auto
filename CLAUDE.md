# DJ AUTO

Programa local para Windows y Linux que mezcla música como un DJ. El plan completo, las fases y los umbrales están en
`PROMPT_DJ_AUTO.md`. Antes de trabajar, lee `ESTADO.md`.

## Reglas que no se rompen

- Trabajar por fases. En cada **PARA**, detenerse y esperar a que el usuario escuche.
- No decir que algo suena bien: reportar lo medido y lo que falta escuchar.
- No cambiar pruebas ni umbrales para que un resultado pase.
- `musica/` es solo lectura. No descargar canciones.
- Todo local, sin API de pago. No subir nada a GitHub (`R0otDrigo/dj-auto`) sin que el usuario lo pida.
- Números ajustables en `config.yaml`. Licencias revisadas en `LICENCIAS.md`.
- Español simple al hablar, en comentarios y en documentación.

## Comandos (PowerShell, desde la raíz)

```powershell
.venv\Scripts\dj-auto.exe app                     # la ventana del programa
.venv\Scripts\dj-auto.exe analizar --max 10      # analiza lo nuevo de musica/; --genero Salsa: solo ese
.venv\Scripts\dj-auto.exe analizar --perfil basico --repetir   # sin GPU y con 4 núcleos
.venv\Scripts\dj-auto.exe revisar                # página para escuchar, votar y corregir
.venv\Scripts\dj-auto.exe mezclar Rakata "Don Omar - Dile"   # 5 transiciones con reporte
.venv\Scripts\dj-auto.exe entrenar --cuantas 5   # uniones nuevas de parejas distintas, para votar rápido
.venv\Scripts\dj-auto.exe dj Cumbia --minutos 8 --pedido "4:00=Gasolina"   # sesión que se mezcla sola
.venv\Scripts\dj-auto.exe vivo Reggaetón --ritmo normal   # por los parlantes, con pedidos por consola
.venv\Scripts\dj-auto.exe base dembow Rakata Dile Ginza   # un edit: varias canciones sobre un solo ritmo
.venv\Scripts\dj-auto.exe exportar fiesta.djauto   # biblioteca ya analizada para otra PC (allá: importar)
.venv\Scripts\dj-auto.exe aprender               # lee las mezclas de DJs de mezclas_dj/ y aprende de sus cambios
.venv\Scripts\dj-auto.exe aprendido              # qué ha aprendido de los votos y de los DJs
.venv\Scripts\dj-auto.exe escuchar               # página para opinar y prueba a ciegas
.venv\Scripts\dj-auto.exe resultados             # resultado a ciegas
.venv\Scripts\dj-auto.exe estado                 # cuenta de veredictos
.venv\Scripts\python.exe -X utf8 -m pytest pruebas -q -n 5 --dist loadfile
```

Instalar dependencias: definir `$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"` y ejecutar `uv sync`.
Python vive en `.python/` porque en AppData la app de Claude lo deja en una carpeta virtualizada.

Cómo funciona por dentro, con fórmulas: `COMO_FUNCIONA.md`. Si cambia un método, actualizarlo.

Mapa del código: `modelos\graphify\.venv\Scripts\graphify.exe extract src --code-only --out .` y luego `graphify.exe explain "Buscador"`.

Todo trabajo pesado va con vigilante, para no colgar la PC (espera turno y memoria libre): `.venv\Scripts\python.exe herramientas\vigilar.py <ruta completa del programa> ...`

## Código

- `diario.py`: votos y medidas, una línea por dato; aguanta un corte de luz. Usarlo siempre en vez de abrir esos `.jsonl` a mano.
- `motor/base_votos.jsonl`: lo ya entrenado, sin comentarios ni canciones; con eso empieza una PC sin votos. Solo se actualiza si el usuario lo pide.
- `evaluacion/*.jsonl` (votos nuevos y comentarios) no se sube nunca. Tampoco citar sus comentarios en documentos, pruebas ni commits: se cuentan con otras palabras.
- `config.py`: configuración y perfiles. `audio.py`: lectura con FFmpeg.
- `analisis/beats.py`: Beat This! con ajuste fino. `analisis/decodificar.py`: pulso y compás de toda la canción.
- `analisis/correccion.py`: correcciones a mano.
- `analisis/clics.py`: WAV de control. `ficha.py`: SQLite. `proceso.py`: une los pasos.
- `revision.py` y `revision.html`: página local de revisión.
- Las correcciones se guardan aparte del análisis automático y no se pierden al volver a analizar.
- `analisis/capas.py`: Demucs. `huella/`: rasgos por fragmento, voz y secciones. `huella/cancion.py` guarda todo en caché. `huella/ganchos.py`: momento hit. `huella/anclas.py`: dónde coinciden fin de frase, sección, acordes, graves y voz (idea de DJustify).
- `motor/`: `matriz.py` compara, `mezclar.py` elige, `estirar.py` ajusta tempo, `medir.py` aplica reglas duras, `sesion.py` escribe, `dj.py` arma sesiones continuas, `gusto.py` aprende de los votos.
- `motor/vivo.py`: un hilo toca y otro calcula; nunca deja silencio. `motor/servicio.py`: el motor como proceso aparte para la ventana (JSON por línea). `motor/aprender.py`: modelo del gusto y recetas que heredan de las votadas buenas.
- `tecnicas/`: un módulo por técnica con la interfaz de `base.py`. El motor las encuentra solo. `piezas.py` no es técnica: subidas, frenos, ecos y la base en vuelta.
- `motor/base_ritmo.py`: edits con base. `portatil.py`: exportar e importar. `ajustes.py`: lo que el usuario elige en la ventana.
- `motor/ondas.py`: por dónde va cada canción en un cambio y la onda de sus instrumentos. `app/ventana/ondas.py` la dibuja; `escenario.py` lleva el único reloj de cuadros.
- `linux/`: DJ AUTO en un contenedor de Podman; `linux/dj-auto ayuda`.
- `app/ventana/`: ventana en PySide6; nunca calcula audio, solo habla con el servicio. `app/tareas.py`: trabajos largos de la ventana (edit, otra PC, mejoras), cada uno en su proceso. `motor/salida.py`: el sonido, también aparte. `herramientas/empacar.py`: arma el instalador.
- `pruebas/test_transiciones.py`: cada queja del usuario al escuchar, convertida en prueba.
- `app/agregar.py`: prepara la música nueva por tandas (`Cola` decide cuál sigue).
- `app/evaluar.py`: página de escucha. `servidor.py`: servidor local común.
- Cierra las páginas abiertas antes de `uv sync`: bloquean `dj-auto.exe`.
- `analisis/estructura.py` y `herramientas/songformer/`: coros con SongFormer en su propio entorno (`modelos/songformer/`).
- `analisis/palabras.py`, `huella/palabras.py` y `herramientas/whisper/`: letra con tiempos, solo para `tecnicas/misma_palabra.py`. Nunca imprimir la letra.
- `tecnicas/inventada.py`: arma una receta nueva de capas para cada pareja.
- `tecnicas/fusion.py`: el puente por pistas; `inventar` elige el plan y `montar` pone los compases sobre la rejilla.
- `motor/entrenar.py`: arma uniones sueltas (`uniones`). `motor/practica.py`: las toca en la pantalla de entrenar, con la misma forma que `Vivo`.
- `motor/parejas.py`: canciones que la persona dijo que no van juntas, en `evaluacion/parejas.jsonl`. Su voto malo no culpa a la técnica.
- `motor/estilos.py`: qué géneros combinan según los votos. `motor/guardadas.py`: mezclas que se repiten iguales, en `evaluacion/guardadas/`.
- `analisis/mezcla_dj.py`: reconoce qué canciones suenan en una mezcla ajena y mide cada cambio. `analisis/mezcla_ciega.py`: encuentra y mide cambios entre canciones que no están; no sabe nada de la voz. `motor/maestros.py`: la lee por trozos, guarda solo medidas (`evaluacion/mezclas_dj.jsonl`) y las usa como padres de fusiones. No cuentan como votos.
- `motor/oficio.py`: cuánto se parece una mezcla a los cambios de los DJs. `previa` lo estima para todas las uniones antes de armar audio; `calificar` lo mide en lo armado. Sin 40 cambios leídos no opina.
- `mezclar.ensayar`: arma, mide y corrige una mezcla. Usarlo siempre en vez de llamar a `render` y `medir` por separado.
