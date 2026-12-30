# DJ AUTO

DJ AUTO mezcla tu música como un DJ en tu PC, con Windows o Linux. Todo corre en tu computadora, sin cuenta ni servicios de pago.

![Modo en vivo: una canción se va y otra entra, con las ondas de sus instrumentos](docs/en_vivo.png)

<sub>Modo en vivo, con canciones de ejemplo. Las ondas se mueven con la música: bajo, batería, melodía y voz.</sub>

Separa cada canción en batería, bajo, melodía y voz, y arma un puente donde las dos suenan sobre la misma base mientras el tempo pasa de a poco de una a otra.

## Qué puedes hacer

- Usarlo en un evento con el modo en vivo (F11): ondas de las dos canciones, cuánto falta para el cambio y botones grandes para mezclar, pedir y votar.
- Dejarlo mezclando solo y pedirle canciones o géneros mientras suena. Si un pedido no combina con lo que está sonando, te avisa y te da opciones.
- Votar cada mezcla. Tus votos cambian lo que elige después. Si dos canciones no combinan, "No van juntas" evita que las vuelva a juntar.
- Darle mezclas de DJs en un solo archivo. Aprende cómo pasan de una canción a otra aunque no tengas esas canciones, y guarda solo medidas, nunca el audio.
- Agregar música por tandas o por género. Cada canción se puede tocar apenas está lista.
- Juntar varias canciones sobre un solo ritmo, o llevar tu biblioteca ya analizada a otra PC.

## Cómo funciona

Beat This! encuentra los golpes y Demucs separa los instrumentos. Si instalas SongFormer, también ubica mejor los coros. Después el programa parte cada canción en fragmentos de 8 beats y califica todas las uniones posibles entre las dos. La nota de cada unión es un promedio con pesos:

$$\text{nota} = \frac{\sum_k w_k\, f_k}{\sum_k w_k}$$

Cada $f_k$ es una medida entre 0 y 1: ritmo, armonía, frase, energía, voz, si respeta el momento más conocido de cada canción, lo que aprendió de tus votos y cuánto se parece a los cambios de los DJs, entre otras. Los pesos $w_k$ están en `config.yaml`.

Las uniones con mejor nota se arman con alguna de sus nueve técnicas, como la fusión por pistas o el cambio de bajo, y se escuchan antes de sonar. Si los golpes quedan desalineados, dos voces se pisan, queda un hueco, salta el volumen o se corta una frase cantada, la descarta y prueba otra. Mientras un proceso toca la música, otro prepara el cambio que sigue.

Así se ve una unión real que armó el programa, entre dos reggaetones de 94 y 96 BPM:

![Las ondas de A, de B y de la mezcla durante el puente](docs/union_ondas.png)

La zona gris es el puente, de unos 20 s. A termina su frase en el compás 2 y la melodía de B entra en el 3. La batería de B toma el relevo en el 5, su bajo en el 7, y en el 9 B queda al frente.

![Los golpes de batería de A y de B donde B toma el relevo](docs/union_golpes.png)

Aquí están los golpes de las dos baterías justo donde cambian. Cada línea es un beat medido en su canción, y 9 de cada 10 caen a 7 ms o menos del otro. Con más de 20 ms, la unión se descarta.

El resto de las fórmulas está en [COMO_FUNCIONA.md](COMO_FUNCIONA.md). Está hecho con Python 3.12, PyTorch, PySide6, FFmpeg y Signalsmith Stretch.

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

## En Linux

Solo hace falta `podman`; no se instala nada más en el sistema.

```bash
linux/dj-auto            # abre la ventana (la primera vez arma la imagen, unos minutos)
linux/dj-auto menu       # la agrega al menú de aplicaciones
linux/dj-auto analizar   # prepara la música nueva de ~/Music/DJ
linux/dj-auto aprender   # aprende de las mezclas de ~/Music/Mezclas-DJ
linux/dj-auto gpu        # opcional: usa tu tarjeta NVIDIA (baja unos 3 GB)
linux/dj-auto parar      # cierra todo
```

Pon tu música en `~/Music/DJ`, con una carpeta por género. El programa solo la lee: canciones preparadas, votos y ajustes quedan en `~/.local/share/dj-auto`.
Usa internet solo para bajar los modelos la primera vez. Con una tarjeta NVIDIA y `linux/dj-auto gpu`, preparar cada canción pasó de unos 2 minutos a unos 20 segundos (RTX 5070 de laptop); sin ella usa el procesador. Con 73 canciones, el motor en vivo llegó a ocupar unos 8 GB de memoria. Lo probé en Arch con Hyprland.

![La pantalla normal: lista de canciones, géneros y pedidos](docs/ventana.png)

## Con qué viene entrenado

Trae lo aprendido de 209 mezclas que califiqué una por una hasta el 26 de diciembre de 2026. Son notas y medidas, sin audio, sin nombres de canciones y sin comentarios. Tus votos se suman a esos y se quedan en tu PC. Lo que aprende de las mezclas de DJs no viaja: cada PC lo aprende de las que le des.

Lo aprendido sirve también para canciones nuevas, porque se basa en medidas como el tempo, la armonía y la técnica, y no en canciones concretas. Una canción nueva solo se analiza una vez.

Si prefieres empezar de cero, pon `votos_de_base: false` en `config.yaml` antes de abrirlo por primera vez.

## Cómo va

Funciona, pero sigue aprendiendo. Esto es lo medido hasta el 26 de diciembre de 2026:

- En el último entrenamiento me gustaron 15 de 26 mezclas, y en la primera sesión en vivo, 3 de 11. La meta es llegar a 8 de cada 10 en 50 votos seguidos.
- Los saltos grandes de tempo casi nunca gustan: con más de 14,5 % de diferencia, 3 de 20. En la fiesta los evita con canciones puente.
- Los valses todavía no los mezcla bien.
- La sesión más larga duró 72 minutos, y pasan las 356 pruebas automáticas.

El detalle, también de lo que salió mal, está en [ESTADO.md](ESTADO.md), y la razón de cada decisión en [DECISIONES.md](DECISIONES.md).

## Licencia

DJ AUTO tiene la licencia [PolyForm Noncommercial 1.0.0](LICENSE.md). Puedes usarlo, estudiarlo, cambiarlo y compartirlo sin fines comerciales.
Para venderlo o usarlo en un negocio necesitas mi permiso.

Los modelos y programas de terceros tienen sus propias licencias, anotadas en [LICENCIAS.md](LICENCIAS.md). La música es de sus dueños.

Lo hice con ayuda de Claude Code.

## In English

DJ AUTO is an app for Windows and Linux that mixes your own music like a DJ, entirely on your PC. It splits each song into drums, bass, melody and vocals, builds a bridge where both songs
play over a shared rhythm, measures the result before playing it and learns from your votes. The source is available for noncommercial use.
