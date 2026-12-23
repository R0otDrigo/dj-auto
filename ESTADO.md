# Estado

**Fase actual:** 1, motor básico. **El usuario ya votó una pareja de cada género. Falta aplicar lo que dijo.**
La fase 0 pasó con 30 de 30 (`evaluacion/fase0_votos.json`) y la revisó `revisor`.

## Funciona

- Capas con Demucs y huella por fragmento de 8 beats. Listas las 18 canciones de reggaetón y cumbia.
- Matriz de compatibilidad, 5 técnicas, reglas duras medidas sobre el audio, puntaje y sorteo con semilla.
- `dj-auto mezclar A B` entrega 5 WAV y `reporte.json`. `dj-auto escuchar` abre la página de opinión y de prueba a ciegas.
- 41 pruebas automáticas pasan. Una rompe mezclas a propósito y comprueba que cada regla lo detecta.

## Mezclas Rakata → Dile, semilla 1

- **Primera tanda** (55 candidatas, 6 de 15 rechazadas): el usuario votó buenas "voz sobre ritmo" y "eco y salida"; malas "cambio de bajo", "corte" y "loop".
  Su comentario: B tiene que oírse unos segundos antes del cambio. Era cierto: en corte, loop y eco B no sonaba nada antes, y en las otras dos su voz tampoco.
- **Segunda tanda** (`__v2`; 51 candidatas, 9 de 15 rechazadas): la voz de B canta de 10 a 26 beats sobre A antes del cambio, sin pisar su voz,
  y todo entra y sale en límites de frase. "Eco y salida" no salió: sus 3 intentos rompieron reglas. Hay dos loops.
  El usuario votó 4 buenas y 1 mala (loop 2:30 → 0:30, "corta la voz al entrar"). Causa: el anticipo abría a mitad de una frase de B. Corregido.

## Una pareja por género, semilla 1

| Género | Pareja | Rechazadas de 15 | Mezclas |
| --- | --- | --- | --- |
| Reggaetón | Gasolina → Dile | 8 | 5 |
| Cumbia | Motor y Motivo → Cariñito | 9 | 5 |
| Salsa | Vivir Mi Vida → La Vida Es Un Carnaval | 0 | 5 |
| Merengue | La Bilirrubina → El Tiburón | 4 | 5 |
| Bachata | Obsesión → Darte un Beso | 6 | 5 |
| Electrónica | One More Time → Wake Me Up | 12 | 3 |

La electrónica se rehízo: un tope interno de 30 ms dejaba sin alinear One More Time (34 ms).
Los golpes pasaron de 22-38 ms a 2-12 ms de separación. 
**Votos: 17 buenas y 11 malas de 28.** Por técnica (buenas de total): loop 5 de 6, cambio de bajo 4 de 5, eco 3 de 5, corte 2 de 3, voz sobre ritmo 3 de 9.
Estas parejas y Rakata → Dile ya se usaron para diseñar: no pueden entrar en las 20 de prueba.

## Medido

| Medida | `potente` | `basico` aproximado (4 núcleos, sin GPU) | Meta `basico` |
| --- | --- | --- | --- |
| Comparar una pareja en la matriz | 5 ms | no medido | |
| Capas y huella, por 4 min de canción | 20 a 54 s con 3 procesos a la vez | 185 s, más unos 15 s de beats | menos de 300 s |
| RAM pico al analizar | no medido | 4,0 GB | menos de 4 GB en la fiesta, no al analizar |
| Generar mezclas | 44 s con 15 renders; la segunda tanda no se midió con la PC libre | 26 s con 5 renders | menos de 30 s por transición |

Es un Core Ultra 9 limitado: una i5 real será más lenta y puede no llegar a las metas.
En `basico`, con solo 5 renders, 3 se rechazaron y quedaron 2 mezclas.

## Falta

- La regla de separación usa el detector de beats, que tiene un sesgo propio por canción. En 9 mezclas dio de 5 a 10 ms
  donde los golpes de batería quedaban de 0 a 6 ms. Rechaza de más: en electrónica rechazó 6 de 10 con golpes a 12 ms o menos. Propuesta: medir con golpes de batería y dejar el límite en 20 ms. Falta que el usuario decida.
- Repetir la medida del perfil `basico` con el anticipo de B.
- Mezclas de VirtualDJ para la prueba a ciegas (pasa con 60 de 100) y fijar las 20 parejas de prueba.
- El 30 de 30 de la fase 0 es sobre canciones con las que también se diseñó el decodificador: falta probar con nuevas.
- Las secciones (coro, verso...) son una estimación sin comprobar.
- La medición de "dos voces juntas" usa las capas de cada canción, no una separación de la mezcla final.
- Decidir qué hacer con la licencia de los pesos de Demucs antes de vender.

## Pedido del usuario para más adelante

- **Debe funcionar con cualquier música, no solo con las canciones de prueba, y entrenarse con estilos variados.**
  Probar cada cambio con varias parejas y géneros, y comprobar con canciones que no se usaron para diseñar. El usuario pone las canciones.
- Fase 3: pantalla llamativa tipo rocola, con las canciones a la vista. Usar la skill de diseño.
- Motor: análisis matemático avanzado, no trucos simples.

## Siguiente paso

Con los votos de `evaluacion/escuchas.jsonl`, en este orden:

1. **Momento hit:** es lo que más repitió el usuario. Encontrar la parte que la gente espera de cada canción, no cortarla en A y usarla al entrar B.
2. **Voz sobre ritmo:** la técnica más floja. Buscar la causa.
3. **Cortes secos** en salsa y merengue (La Bilirrubina → El Tiburón, cambio de bajo, segundo 8,4).
4. **B entra sin cuerpo:** en cumbia pidió una base o más graves.

Pendiente de que el usuario decida: medir la separación con golpes de batería, con el mismo límite de 20 ms.
