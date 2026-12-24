---
name: evaluar-a-ciegas
description: Prepara la prueba a ciegas contra otra mezcla y calcula resultados. Usar para comparar con VirtualDJ, djay o un DJ humano.
---

1. Las parejas son las 20 de `evaluacion/parejas_prueba.json`. Están fijas: no se cambian ni se usan para diseñar o entrenar.
2. Generar la nuestra con `dj-auto mezclar` y quedarse con la primera, sin elegir a mano.
3. La otra mezcla la entrega el usuario. Si falta, pedirla. No simularla.
4. `dj-auto escuchar` presenta los pares al azar, sin nombres y al mismo volumen.
5. `dj-auto resultados` da la cuenta. Pasa con 60 de 100. Con menos votos, decir que todavía no alcanza.
