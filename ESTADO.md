# Estado

**Fase actual:** 1, motor básico. **En PARA: el usuario debe escuchar las primeras 5 mezclas antes de ajustar nada.**
La fase 0 pasó con 30 de 30 (`evaluacion/fase0_votos.json`) y la revisó `revisor`.

## Funciona

- Capas con Demucs y huella por fragmento de 8 beats. Listas las 18 canciones de reggaetón y cumbia.
- Matriz de compatibilidad, 5 técnicas, reglas duras medidas sobre el audio, puntaje y sorteo con semilla.
- `dj-auto mezclar A B` entrega 5 WAV y `reporte.json`. `dj-auto escuchar` abre la página de opinión y de prueba a ciegas.
- 36 pruebas automáticas pasan. Una rompe mezclas a propósito y comprueba que cada regla lo detecta.

## Primeras 5 mezclas: Rakata → Dile, semilla 1

55 candidatas, 15 renderizadas, 6 rechazadas por reglas duras. La más justa es "eco y salida": beats a 18,1 ms, con límite de 20.

## Medido

| Medida | `potente` | `basico` aproximado (4 núcleos, sin GPU) | Meta `basico` |
| --- | --- | --- | --- |
| Comparar una pareja en la matriz | 5 ms | no medido | |
| Capas y huella, por 4 min de canción | 20 a 54 s con 3 procesos a la vez | 185 s, más unos 15 s de beats | menos de 300 s |
| RAM pico al analizar | no medido | 4,0 GB | menos de 4 GB en la fiesta, no al analizar |
| Generar mezclas | 44 s con 15 renders | 26 s con 5 renders | menos de 30 s por transición |

Es un Core Ultra 9 limitado: una i5 real será más lenta y puede no llegar a las metas.
En `basico`, con solo 5 renders, 3 se rechazaron y quedaron 2 mezclas.

## Falta

- Opinión del usuario sobre las 5 mezclas.
- Mezclas de VirtualDJ para la prueba a ciegas (pasa con 60 de 100) y fijar las 20 parejas de prueba.
- El 30 de 30 de la fase 0 es sobre canciones con las que también se diseñó el decodificador: falta probar con nuevas.
- Las secciones (coro, verso...) son una estimación sin comprobar.
- La medición de "dos voces juntas" usa las capas de cada canción, no una separación de la mezcla final.
- Decidir qué hacer con la licencia de los pesos de Demucs antes de vender.

## Pedido del usuario para más adelante

- Fase 3: pantalla llamativa tipo rocola, con las canciones a la vista. Usar la skill de diseño.
- Motor: análisis matemático avanzado, no trucos simples.

## Siguiente paso

Leer `evaluacion/escuchas.jsonl` y ajustar según los errores que marcó el usuario.
