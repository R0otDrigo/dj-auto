# Estado

**Fase actual:** 3, programa con ventana. Todo lo del plan que no necesita oídos ni otra PC está hecho, salvo lo que dice "Falta".
La fase 0 pasó con 30 de 30 (`evaluacion/fase0_votos.json`). Las metas de oído de las fases 1 y 2 siguen abiertas: ver "Solo lo puede cerrar el usuario".

## Qué hay

- **Ventana** (`dj-auto app`): lo que suena, lo que sigue, pedidos por canción o género, Buena/Mala tras cada cambio, avisos si un pedido no cabe, agregar música, hacer un edit, llevar la biblioteca a otra PC e instalar mejoras.
- **DJ continuo** (`dj` y `vivo`): elige, mezcla sin parar, atiende pedidos y aprende de cada voto en esta PC, sin internet.
- **7 técnicas**: cambio de bajo, corte en el uno, eco y salida, loop que se acorta, voz sobre ritmo, puente con eco (tempos lejanos) e inventada.
  La inventada arma una receta nueva por pareja y cubre capas, adelanto del coro, filtro, freno y rampa de tempo del plan.
- **Edits con base** (`base`): 2 a 6 canciones sobre un solo ritmo, en WAV y MP3.
- **Biblioteca portátil** (`exportar`, `importar`): una PC analiza y otra solo mezcla.
- **Instalador** (`herramientas/empacar.py`): versión para PC sin tarjeta. Los modelos sin licencia clara se bajan aparte.
- **Seis guías** en `.claude/skills/`, las del plan.

## Las quejas de las sesiones `__v3` y qué se hizo

`__v3` tuvo 6 buenas de 17 (`__v2`: 9 de 13). Se midieron los 109 audios votados antes de cambiar nada.

| Queja | Causa medida | Cambio |
| --- | --- | --- |
| Suena opaco | Muchas canciones se apagan solas al final y quedaba el bombo solo; el filtro "baja" quitaba 27 dB de agudos | La base del coro de A sigue girando bajo B; se quitó ese filtro; la búsqueda cuida los agudos; regla de 2,5 s |
| Cortes bruscos | De 7 mezclas de menos de 2 s, ninguna gustó | Regla de 2 s como mínimo; corte y eco exigen anticipo de B |
| Transición vacía | Puentes sin voz ni fuerza | Regla de 1,5 s; la voz pasa de A a B |
| No respeta el hit | A salía justo antes de su coro: 6 buenas de 16, contra 51 de 93 en el resto | A no se va en los 8 compases antes de su coro, salvo último recurso |
| Se pierde el ambiente | No se miraba el tipo de ritmo | Factor `ambiente`. **Predice poco los votos (0,53; azar 0,50)** |

En las mismas 11 mezclas de prueba, lo opaco pasó de hasta 10,7 s a 0 s. **Eso no prueba que gusten más: falta el oído.**
Cada queja es ahora una prueba en `pruebas/test_transiciones.py`.

## Sesiones `__v4`, para votar

| Sesión | Dura | Cálculo | El pedido entró en | Cambios |
| --- | --- | --- | --- | --- |
| Cumbia, con Gasolina pedida | 8,0 min | 129 s | 29 s | inventada, loop, inventada, voz sobre ritmo |
| Electrónica, con merengue pedido | 8,2 min | 101 s | 13 s | inventada, puente con eco, loop, corte en el uno |
| Reggaetón, con salsa pedida | 8,0 min | 224 s, junto con otros trabajos | 46 s | inventada, puente con eco, inventada |

En los 11 cambios: vacío 0 s, opaco 1,7 s como mucho (límite 2,5) y separación de 17 ms como mucho (límite 20).
Aviso: con estas mismas medidas, las `__v3` solo tenían 2 opacas de 17. Medir mejor no garantiza gustar más.

Edits en `salidas/edits/`: dembow (103 s), cumbia (101 s) y dembow con mezcla de géneros (130 s). Ninguna regla rota; separación máxima 15,1 ms.

## Aprendizaje

- 109 votos, 57 buenos. Inventada 9 de 13, loop 15 de 27, voz sobre ritmo 8 de 21, corte 8 de 19, eco 8 de 13, cambio de bajo 9 de 16.
- Examen con votos no vistos: 54 % contra 52 % del promedio por técnica. **Todavía no es una ventaja comprobada**; por eso influye solo un 31 %.
- El costo no crece: se rehace en unos 0,04 s aunque haya 5.000 votos.
- Aprende a elegir y a combinar piezas. No programa piezas nuevas.
- 20 parejas reservadas en `evaluacion/parejas_prueba.json`: sus votos se guardan y no enseñan.

## Medido

Pruebas: 186 de 186 pasan (24 de diciembre de 2026).

| Medida | `potente` | `basico` aproximado (4 núcleos, sin GPU) | Meta `basico` |
| --- | --- | --- | --- |
| Cálculo por cambio en una sesión | 25 a 32 s con la PC libre | sesión de 4 min: 47 s de trabajo en total | menos de 30 s |
| RAM en la fiesta | hasta unos 3,8 GB | 2,1 GB | menos de 4 GB |
| Analizar una canción de 4 min | 20 a 54 s | unos 200 s | menos de 300 s |
| Ruta con 500 canciones simuladas | menos de 2 s | no medido | |

- Es un Core Ultra 9 limitado: una i5 real será más lenta.
- SongFormer sin tarjeta pide 8,8 GB de RAM. En una PC más chica los coros quedan estimados.
- Motor del programa empaquetado, sin tarjeta y mudo: importa 3 canciones, toca, pausa, atiende un pedido, cambia y guarda el voto. 0 cortes en 1,7 min, 28 s para preparar un cambio, 2,1 GB de RAM y cierre en 3,3 s. El instalador nuevo (16:04) no se volvió a instalar; el anterior sí.
- La ventana en ensayo mudo: 0 cortes en 4,5 min y 2 cambios, motor con 6,2 GB de RAM en `potente`, cierre en 5,4 s. Con parlantes reales no se ha probado.
- Estirar congelaba el motor hasta 2,9 s; ahora va en procesos ayudantes y lo peor es 0,05 s. Con 4 núcleos el ayudante usa 33 MB.
- La memoria se protege sola: el vigilante espera turno y espacio, y guarda la misma parte de RAM en cualquier PC.

## Falta

- Medir una fiesta de varias horas (que la memoria no crezca). El script de medida existe; la corrida se detuvo.
- Técnica "misma palabra" (necesita Whisper). Se empezó y se canceló: queda un borrador en `herramientas/whisper/`, sin usar.
- Revisión por alguien que no participó (`revisor`): se canceló. La revisión la hizo el mismo autor y encontró un fallo: los votos reservados enseñaban por `gusto.py`. Ya está corregido.
- En la ventana, sin probar de verdad: descargar las mejoras, agregar música mientras suena otra, un cambio de canción mientras se hace un edit y la advertencia de "no se puede mezclar" (solo con motor falso).
- "Mezclar ya" con un pedido ya listo no lo adelanta: solo avisa que viene en camino.
- Modelo 1 del plan: 36 canciones no alcanzan, memorizaría.
- La medida de "dos voces juntas" usa las capas de cada canción, no una separación de la mezcla final.

## Solo lo puede cerrar el usuario

1. Escuchar y votar las sesiones `__v4` y los tres edits.
2. Probar la ventana con parlantes reales.
3. Instalar en otra PC, mejor una i5 sin tarjeta. El instalador no está firmado: Windows puede advertir.
4. Mezclas de VirtualDJ de las 20 parejas, para la prueba a ciegas (pasa con 60 de 100).
5. Más canciones: hacia 500, y de géneros nuevos.
6. Decidir si se publica como código abierto. Para vender siguen sin resolver los pesos de Demucs y SongFormer.
