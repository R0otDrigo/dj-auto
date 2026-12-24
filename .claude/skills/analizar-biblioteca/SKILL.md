---
name: analizar-biblioteca
description: Analiza canciones nuevas de musica/ y reporta las dudosas. Usar cuando el usuario copie canciones o pida analizar.
---

`musica/` es de solo lectura. El género sale de la subcarpeta.

1. `.venv\Scripts\dj-auto.exe estado` para ver cuántas hay.
2. Con vigilante y de a 10: `.venv\Scripts\python.exe herramientas\vigilar.py <raíz>\.venv\Scripts\python.exe -X utf8 -m dj_auto.cli analizar --max 10`
3. Repetir hasta que no quede ninguna. También marca los coros con SongFormer.
4. Reportar las que quedaron "por revisar" (confianza baja) y las que dieron error, con su motivo. No corregirlas por adivinanza: el usuario las escucha con `dj-auto revisar`.

No hace falta la canción completa en la otra PC: `exportar` y `importar` llevan el resultado.
