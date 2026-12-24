---
name: nueva-tecnica
description: Crea una técnica de mezcla con su módulo y sus pruebas. Usar cuando haga falta un tipo de transición que no existe.
---

1. Ver si ya se logra con una pieza nueva en `tecnicas/piezas.py` dentro de `inventada`. Es lo más barato y el usuario prefiere variedad.
2. Si no, un módulo en `src/dj_auto/tecnicas/` con una clase que herede de `base.Tecnica`: `requisitos`, `factores`, `viable`, `render`. El motor la encuentra solo.
3. `render` devuelve `Mezcla` con `inicio`, `entrada`, `fin`, `a_cruda` y `b_cruda` ya alineadas: las medidas dependen de eso.
4. Añadir su nombre a `TECNICAS` en `motor/aprender.py` para que los votos la reconozcan.
5. Pruebas en `pruebas/test_motor.py` (`test_las_tecnicas_cumplen_las_reglas`). No tocar umbrales para que pase.
6. Probar con parejas de varios géneros, no solo reggaetón, y mirar cuántas se rechazan y por qué.
