# DJ AUTO

DJ AUTO mezcla tu música como un DJ, en tu propia PC con Windows. No usa la nube, no pide cuenta y no necesita servicios de pago.

![La ventana de DJ AUTO, con canciones de ejemplo](docs/ventana.png)

Primero separa cada canción en batería, bajo, melodía y voz. Después compara los fragmentos de una con los de la otra y arma un puente donde las dos suenan juntas
sobre la misma base, mientras el tempo pasa poco a poco de la primera a la segunda.

## Qué puedes hacer

- Dejarlo mezclando solo y pedirle canciones o géneros mientras suena. Si un pedido no combina con lo que está sonando, te avisa y te da opciones.
- Calificar cada mezcla. Tus votos cambian lo que elige después.
- Darle mezclas de DJs en un solo archivo. Mide cómo pasa el DJ de una canción a otra, aunque no las tengas, y guarda esas medidas, nunca el audio.
- Agregar música por tandas o por género. Cada canción se puede tocar apenas está lista, sin esperar a las demás.
- Juntar varias canciones sobre un solo ritmo, o llevar tu biblioteca ya analizada a otra PC.

Usa nueve técnicas, entre ellas la fusión por pistas, el cambio de bajo y la voz de una canción sobre el ritmo de otra. También inventa recetas para cada pareja.

## Cómo funciona

1. Beat This! encuentra los golpes y Demucs separa los instrumentos. Si instalas SongFormer, también ubica mejor los coros.
2. El programa compara cada fragmento de las dos canciones por ritmo, armonía, frase, energía y voz, y busca que no se pierda la parte más conocida de ninguna.
3. Si dos canciones no combinan, toca "No van juntas": no las vuelve a juntar solo y no culpa al efecto. Se puede deshacer.
4. Cada técnica propone sus puentes. La fusión sortea 600 planes por pareja y elige uno con lo que aprendió de los votos.
5. Antes de que suene, mide el resultado: golpes desalineados, voces encimadas, ratos vacíos u opacos y saltos de volumen. Si algo pasa los límites de `config.yaml`, prueba otra mezcla.
6. Mientras un proceso toca la música, otro calcula el cambio que sigue.

En [COMO_FUNCIONA.md](COMO_FUNCIONA.md) está la explicación completa, con las fórmulas.

Está hecho con Python 3.12, PyTorch, PySide6, FFmpeg y Signalsmith Stretch.

## Instalar en Windows

Necesitas Windows 10 u 11 (solo lo probé en 11), [uv](https://docs.astral.sh/uv/) y FFmpeg, que se instala con `winget install Gyan.FFmpeg.Shared`.
Con una tarjeta NVIDIA analiza más rápido, pero también funciona sin ella.

```powershell
git clone https://github.com/R0otDrigo/dj-auto.git
cd dj-auto
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"
uv sync
.venv\Scripts\dj-auto.exe app
```

La primera vez descarga los modelos de su fuente oficial. La música la pones tú: agrégala desde la ventana o cópiala en `musica/`, con una carpeta por género.
Los demás comandos están en [CLAUDE.md](CLAUDE.md).

Si prefieres un instalador de doble clic, lo arma `.venv\Scripts\python.exe herramientas\empacar.py`. Para eso hace falta Inno Setup 6.

## Con qué viene entrenado

Trae lo aprendido de 140 mezclas que califiqué una por una. Son notas y medidas, sin audio ni nombres de canciones. Tus votos se suman a esos y se quedan en tu PC.
Si prefieres empezar de cero, pon `votos_de_base: false` en `config.yaml` antes de abrirlo por primera vez.

## Cómo va

Funciona, pero sigue en entrenamiento. Esto es lo medido hasta el 25 de diciembre de 2026:

- En las últimas cuatro tandas de entrenamiento me gustaron 13 de 20 mezclas. En la primera sesión en vivo, solo 3 de 11; desde entonces cambié cómo elige, y falta volver a votar. La meta es llegar a 8 de cada 10 en 50 votos seguidos.
- La parte que intenta adivinar si una mezcla va a gustar acierta el 57 % de las veces. Una moneda acierta el 50 %, así que todavía ayuda muy poco.
- También compara cada mezcla con 134 cambios hechos por DJs. Eso separa las buenas de las malas algo mejor, pero falta comprobarlo con votos nuevos.
- La sesión más larga duró 72 minutos, sin parlantes conectados.
- Los valses todavía no los mezcla bien.
- Pasan las 347 pruebas automáticas.

En [ESTADO.md](ESTADO.md) está el detalle, también de lo que salió mal, y en [DECISIONES.md](DECISIONES.md) la razón de cada decisión.

## Licencia

DJ AUTO tiene la licencia [PolyForm Noncommercial 1.0.0](LICENSE.md). Puedes usarlo, estudiarlo, cambiarlo y compartirlo sin fines comerciales.
Para venderlo o usarlo en un negocio necesitas mi permiso.

Los modelos y programas de terceros tienen sus propias licencias, anotadas en [LICENCIAS.md](LICENCIAS.md). La música es de sus dueños.

Lo hice con ayuda de Claude Code.

## In English

DJ AUTO is a Windows app that mixes your own music like a DJ, entirely on your PC. It splits each song into drums, bass, melody and vocals, builds a bridge where both songs
play over a shared rhythm, measures the result before playing it and learns from your votes. The source is available for noncommercial use.
