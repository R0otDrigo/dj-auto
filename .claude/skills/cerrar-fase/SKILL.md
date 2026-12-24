---
name: cerrar-fase
description: Corre las pruebas, llama a revisor y actualiza ESTADO.md. Usar al terminar una fase o antes de pedir al usuario que escuche.
---

1. Todas las pruebas: `.venv\Scripts\python.exe -X utf8 -m pytest pruebas -q -n 5 --dist loadfile` con vigilante. Reportar las que fallen tal como salen.
2. Agente `revisor`, que no participó en el trabajo. Corregir lo grave y anotar lo demás.
3. Actualizar `ESTADO.md` (qué funciona, qué se midió, qué falta), `DECISIONES.md` y `LICENCIAS.md`.
4. Commit local. Nada de música, audio, modelos ni datos personales. No subir a GitHub sin que el usuario lo pida.
5. Detenerse y decir qué archivo escuchar y qué se espera del usuario.
