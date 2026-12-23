# DJ AUTO

Programa local para Windows que mezcla música como un DJ. El plan completo, las fases y los umbrales están en
`PROMPT_DJ_AUTO.md`. Antes de trabajar, lee `ESTADO.md`.

## Reglas que no se rompen

- Trabajar por fases. En cada **PARA**, detenerse y esperar a que el usuario escuche.
- No decir que algo suena bien: reportar lo medido y lo que falta escuchar.
- No cambiar pruebas ni umbrales para que un resultado pase.
- `musica/` es solo lectura. No descargar canciones.
- Todo local, sin API de pago. No subir nada a GitHub sin que el usuario lo pida.
- Números ajustables en `config.yaml`. Licencias revisadas en `LICENCIAS.md`.
- Español simple al hablar, en comentarios y en documentación.

## Comandos (PowerShell, desde la raíz)

```powershell
.venv\Scripts\dj-auto.exe analizar --max 10      # analiza lo nuevo de musica/
.venv\Scripts\dj-auto.exe analizar --perfil basico --repetir   # sin GPU y con 4 núcleos
.venv\Scripts\dj-auto.exe revisar                # página para escuchar, votar y corregir
.venv\Scripts\dj-auto.exe estado                 # cuenta de veredictos
.venv\Scripts\python.exe -X utf8 -m pytest pruebas -q -n 4
```

Instalar dependencias: definir `$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"` y ejecutar `uv sync`.
Python vive en `.python/` porque en AppData la app de Claude lo deja en una carpeta virtualizada.

## Código

- `config.py`: configuración y perfiles. `audio.py`: lectura con FFmpeg.
- `analisis/beats.py`: Beat This! con ajuste fino. `analisis/decodificar.py`: pulso y compás de toda la canción.
- `analisis/correccion.py`: correcciones a mano.
- `analisis/clics.py`: WAV de control. `ficha.py`: SQLite. `proceso.py`: une los pasos.
- `revision.py` y `revision.html`: página local de revisión.
- Las correcciones se guardan aparte del análisis automático y no se pierden al volver a analizar.
