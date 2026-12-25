# DJ AUTO

Programa para Windows que mezcla tu música como un DJ. Corre entero en tu PC: sin nube, sin cuentas y sin API de pago.

![La ventana de DJ AUTO, con canciones de ejemplo](docs/ventana.png)

No une el final de una canción con el inicio de la otra. Separa cada una en batería, bajo, melodía y voz, compara sus fragmentos y arma un puente donde
las dos conviven sobre una base común, llevando el tempo de una a la otra.

## Qué hace

- **Mezcla sin parar** y atiende pedidos por canción o por género mientras suena. Si un pedido no combina, avisa y da opciones.
- **Nueve técnicas**: fusión por pistas, relevo de bases, cambio de bajo, loops, voz sobre ritmo y otras, además de recetas que inventa para cada pareja.
- **Mide cada mezcla antes de tocarla**: golpes desalineados, voces encimadas, ratos vacíos u opacos y saltos de volumen. Si no cumple, prueba otra.
- **Aprende de tus votos** en tu PC. También de mezclas de DJs en un solo archivo: reconoce qué canciones tuyas suenan y mide cada cambio. Guarda medidas, nunca audio.
- **Prepara la música por tandas o por género**, y cada canción se puede tocar apenas está lista.
- Hace edits de varias canciones sobre un solo ritmo y lleva la biblioteca ya analizada a otra PC.

## Cómo funciona

1. **Escuchar.** Beat This! encuentra los golpes y Demucs separa los instrumentos. Con SongFormer, opcional, encuentra mejor los coros.
2. **Comparar.** Cada fragmento de A contra cada fragmento de B: ritmo, armonía, frase, energía, voz y momento más conocido.
3. **Armar.** Cada técnica propone puentes. La fusión sortea 600 planes por pareja y elige con lo aprendido de los votos.
4. **Medir y corregir.** Lo que no cumple las reglas de `config.yaml` no suena.
5. **Tocar.** Un proceso toca y otro calcula, para que la música no espere.

Python 3.12, PyTorch, PySide6, FFmpeg y Signalsmith Stretch.

## Instalar

Hace falta Windows 10 u 11 (probado solo en 11), [uv](https://docs.astral.sh/uv/) y FFmpeg (`winget install Gyan.FFmpeg.Shared`). Una tarjeta NVIDIA acelera el análisis, pero no es obligatoria.

```powershell
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"
uv sync
.venv\Scripts\dj-auto.exe app
```

La primera vez descarga los modelos de su fuente oficial. **No trae música**: agrega la tuya desde la ventana, o ponla en `musica/`, en una carpeta por género.
Los demás comandos están en [CLAUDE.md](CLAUDE.md).

## En qué estado está

Funciona, pero todavía se está entrenando. Al 24 de diciembre de 2026:

- 308 pruebas automáticas pasan. Eso dice que funciona, no que guste.
- Con la forma actual de mezclar, 13 de las últimas 20 mezclas votadas fueron buenas. La meta es 8 de cada 10 en 50 votos seguidos.
- La sesión más larga probada fue de 72 minutos, sin parlantes. Los valses todavía no se mezclan bien.

El detalle, con lo que salió mal, está en [ESTADO.md](ESTADO.md), y el porqué de cada decisión en [DECISIONES.md](DECISIONES.md).

## Licencia

[PolyForm Noncommercial 1.0.0](LICENSE.md): puedes usarlo, estudiarlo, cambiarlo y compartirlo **sin fines comerciales**. No se puede vender ni usar en un negocio sin permiso del autor.
El código está a la vista, pero no es "código abierto" en el sentido estricto, que sí permite vender.

Los modelos y programas de terceros tienen sus propias licencias, revisadas en [LICENCIAS.md](LICENCIAS.md). Los derechos de la música son de sus dueños.

Hecho con ayuda de Claude Code.

---

**In English:** DJ AUTO is a local Windows app that mixes your own music like a DJ. It separates each track into stems, compares every fragment of one song with the next,
builds a bridge where both play over a shared rhythm, checks it against hard rules and learns from your votes. Source available for noncommercial use.
