---
name: medir-rendimiento
description: Compara los perfiles de equipo con las metas del plan. Usar tras cambios en el análisis, el motor o el modo en vivo.
---

Metas de `basico`: cada transición en menos de 30 s, menos de 4 GB durante la fiesta y análisis en menos de 5 min por canción de 4 min.

1. Cerrar otros trabajos pesados: si compiten por el procesador, los tiempos no valen.
2. Correr siempre con `herramientas\vigilar.py`. `--perfil basico` limita a 4 núcleos y sin tarjeta.
3. Medir tiempo por transición, RAM del proceso con sus hijos y si la RAM crece con las horas.
4. Separar lo medido de lo estimado: es un Core Ultra 9 limitado, una i5 real será más lenta.
5. Anotar en la tabla "Medido" de `ESTADO.md` con la fecha.
