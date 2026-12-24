---
name: probar-mezcla
description: Recibe dos canciones y entrega hasta 5 transiciones con su reporte. Usar cuando el usuario quiera oír cómo se une una pareja.
---

1. `.venv\Scripts\dj-auto.exe mezclar "A" "B" --semilla 1` con `herramientas\vigilar.py`.
2. Leer `salidas/mezclas/<sesión>/reporte.json`: técnica, factores, medidas, notas y las rechazadas con la regla que rompieron.
3. Abrir la página: `.venv\Scripts\dj-auto.exe escuchar`.
4. Contar lo medido y qué falta escuchar. Nunca decir que suena bien.

Si la pareja está en `evaluacion/parejas_prueba.json`, avisar: es solo para la prueba a ciegas y no se usa para diseñar.
