# Estado

**Fase actual:** 3, programa con ventana. Todo lo del plan que no necesita oídos ni otra PC está hecho, salvo lo que dice "Falta".
La fase 0 pasó con 30 de 30 (`evaluacion/fase0_votos.json`). Las metas de oído de las fases 1 y 2 siguen abiertas: ver "Solo lo puede cerrar el usuario".

## Qué hay

- **Ventana** (`dj-auto app`): lo que suena, lo que sigue, pedidos por canción o género, Muy buena/Buena/Mala tras cada cambio, guardar una mezcla, avisos si un pedido no cabe o no combina, agregar música, hacer un edit, llevar la biblioteca a otra PC e instalar mejoras.
- **DJ continuo** (`dj` y `vivo`): elige, mezcla sin parar, atiende pedidos y aprende de cada voto en esta PC, sin internet.
- **9 técnicas**. Nuevas el 24 de diciembre: fusión por pistas, fusión con la voz de A y relevo de bases (tempos lejanos). Siguen cambio de bajo, eco y salida,
  loop que se acorta, voz sobre ritmo, misma palabra (rara) e inventada. **Se quitaron el corte y el puente con eco**.
- **Entrenar** (botón de la ventana o `entrenar`): suenan solo los cambios, uno tras otro, y cada voto pasa al siguiente. Aquí prueba cosas nuevas; en la fiesta no.
- **Muy buena**: pesa el doble y deja el doble de hijos. **Guardar**: esa mezcla se repite igual y esas dos canciones van juntas más seguido. Se quitan desde "Lo que aprendió".
- **Géneros que no combinan**: salen de los votos. Hoy evita Reggaetón con Salsa (0 de 7) y Electrónica con Merengue (0 de 4), salvo que alguien lo pida.
- **Pedido que no combina**: avisa antes si esos géneros casi nunca gustaron juntos. Si no encuentra mezcla, pregunta con tres botones: poner antes una canción que sí combine, ponerla igual o seguir sin el pedido. La música no para mientras tanto.
- **Preparar música por tandas**: 5 de cada género por vuelta, o primero el género que se elija (se puede cambiar a mitad de camino), y todas o solo 10, 25 o 50. Cada canción se puede tocar apenas está lista. Los coros se buscan cada 10. Por consola: `analizar --genero Salsa`.
- **Edits con base** (`base`): 2 a 6 canciones sobre un solo ritmo, en WAV y MP3.
- **Si algo falla**: si una canción no se deja mezclar a ritmo, sale con un relevo de bases y se avisa; si el motor muere, la canción sigue sonando y la ventana lo reabre sola; una canción dañada se aparta; un voto a medias no borra los demás; si se va el parlante, espera a que vuelva.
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

## Sesiones `__v4`: 3 buenas de 11

Todas cumplían las reglas (vacío 0 s, opaco 1,7 s, separación 17 ms como mucho). **Cumplir las reglas no significa que guste.**
Quejas: se pierde el hit de A, voces cortadas, el final de A queda mal bajo B. Por eso se cambió la forma de mezclar.

## Fusión por pistas: PARA, falta escuchar la cuarta tanda

Primera tanda (`entrenar-20261224-175407`): **3 buenas de 5**. Quejas: la voz de A se corta pronto, queda un rato largo sin nadie cantando y se pierde el hit de A.
Causa medida: A callaba al empezar el puente aunque seguía cantando, y nadie cantaba por 16 a 25 s. Ahora A termina sus frases y B canta apenas A calla.

| Pareja repetida | Sin cantante antes | Ahora |
| --- | --- | --- |
| Dile → Nunca Es Suficiente | 17 s | menos de 4 s |
| Ginza → Llorarás | 25 s | menos de 4 s en el puente |
| Rakata → Tití Me Preguntó | 16 s | 4 s |

Segunda tanda (`entrenar-20261224-182552`): **2 buenas de 5**. En las 3 malas el usuario dijo que esas canciones no se deben mezclar, no que la mezcla estuviera mal.
En los 130 votos: mismo género 58 de 109 (53 %), géneros distintos 7 de 21 (33 %). Por eso ahora aprende qué géneros combinan, y esas malas no le quitan puntos a la técnica.
De las 2 buenas: un cambio quedó algo seco y en la otra A salió muy pronto. La base ya no cambia justo en el último compás y A canta más.

Tercera tanda (`entrenar-20261224-190018`): **4 buenas de 5**. Dile → Nunca Es Suficiente y Rakata → Tití Me Preguntó, que se repetían, fueron buenas las dos.
La mala fue Elsa → Llorarás. Llorarás ya entró mal 4 de 4 veces: su batería y su bajo golpean igual de fuerte en el beat que entre beats, y el pulso puede estar corrido medio beat.
**No se cambió nada por eso**: se corrige a mano en `revisar`.

Queja en TQG → Hawái (inventada, buena): un rato largo sin voz. Eran 11,5 s sin nadie cantando. Había dos causas en la inventada:
A callaba aunque B todavía no cantara, y si A empezaba una frase justo antes del puente, al callar esa callaban todas las siguientes.

| Rato sin voz en 6 parejas, 12 mezclas | Antes | Ahora |
| --- | --- | --- |
| TQG → Hawái | 11,8 y 16,9 s | 2,2 y 1,4 s |
| Promedio | 8,1 s | 3,9 s |
| Mezclas con más de 8 s | 7 de 12 | 1 de 12 |

La que queda es Titanium → Wake Me Up, y además no pasa las reglas. Falta el oído.

- Antes de este cambio, la fusión cumplió en 25 de 30 intentos (10 parejas) y el relevo de bases en 5 de 6 (3 parejas). Lo que falla es sobre todo salsa y cumbia en vivo, por el pulso que se mueve.
- La corrección rescata mezclas de 22 a 27 ms y las deja en menos de 20.
- De 383 parejas al azar, 370 tienen alguna mezcla posible sin el corte ni el eco.

Edits en `salidas/edits/`: dembow (103 s), cumbia (101 s) y dembow con mezcla de géneros (130 s). Ninguna regla rota; separación máxima 15,1 ms.

## Aprendizaje

- 135 votos, 69 buenos. Fusión por pistas 5 de 8, fusión con la voz de A 1 de 3, relevo de bases 2 de 3, inventada 11 de 19, loop 16 de 29, voz sobre ritmo 9 de 22, corte 8 de 20, eco 8 de 13, cambio de bajo 9 de 16, puente con eco 0 de 2.
- Mismo género 60 de 111 (54 %), géneros distintos 9 de 24 (38 %).
- Examen con votos no vistos: 57 % contra 55 % del promedio por técnica. **No es una ventaja comprobada y hoy no influye** (0 %).
- El costo no crece: se rehace en unos 0,04 s aunque haya 5.000 votos.
- Aprende a elegir y a combinar piezas. No programa piezas nuevas.
- 20 parejas reservadas en `evaluacion/parejas_prueba.json`: sus votos se guardan y no enseñan.

## Medido

Pruebas: 286 de 286 pasan (24 de diciembre de 2026).

| Medida | `potente` | `basico` aproximado (4 núcleos, sin GPU) | Meta `basico` |
| --- | --- | --- | --- |
| Cálculo por cambio en una sesión | 25 a 32 s con la PC libre | sesión de 4 min: 47 s de trabajo en total | menos de 30 s |
| RAM en la fiesta | hasta unos 3,8 GB | 2,1 GB | menos de 4 GB |
| Preparar una canción para la fiesta | 16 a 46 s, con 4 núcleos | unos 200 s | menos de 300 s |
| Ruta con 500 canciones simuladas | menos de 2 s | no medido | |

- Es un Core Ultra 9 limitado: una i5 real será más lenta.
- SongFormer sin tarjeta pide 8,8 GB de RAM. En una PC más chica los coros quedan estimados.
- Motor del programa empaquetado, sin tarjeta y mudo: importa 3 canciones, toca, pausa, atiende un pedido, cambia y guarda el voto. 0 cortes en 1,7 min, 28 s para preparar un cambio, 2,1 GB de RAM y cierre en 3,3 s. El instalador nuevo (16:04) no se volvió a instalar; el anterior sí.
- Entrenar con el motor real y mudo, 110 s: primera unión a los 15 s, 0 cortes, 4 GB de RAM. Armar cada unión tarda de 7 a 27 s, menos de lo que dura escucharla.
- Biblioteca vacía aparte, con canciones reales: la primera lista a los 26 s, tres a los 60 s y diez a los 256 s. Después las cuatro pistas se empezaron a leer y guardar a la vez: de 3,8 a 1,1 s al guardar y de 1,2 a 0,4 s al leer.
- Los coros y la letra de 2 canciones tardaron 81 s, contando abrir los modelos. Falta medir una tanda completa de 10.
- Un archivo dañado se avisa y la próxima vez va al final, para que no atasque a las demás.
- La ventana en ensayo mudo: 0 cortes en 4,5 min y 2 cambios, motor con 6,2 GB de RAM en `potente`, cierre en 5,4 s. Con parlantes reales no se ha probado.
- Estirar congelaba el motor hasta 2,9 s; ahora va en procesos ayudantes y lo peor es 0,05 s. Con 4 núcleos el ayudante usa 33 MB.
- La memoria se protege sola: el vigilante espera turno y espacio, y guarda la misma parte de RAM en cualquier PC.

## Revisión independiente (24 de diciembre de 2026)

La hizo un agente que no participó. Encontró 2 fallos graves, 11 medios y 7 leves que las pruebas no veían. Se corrigieron todos los de código;
los que son diferencias con el plan están anotados en `DECISIONES.md` o en "Falta". Las pruebas nuevas están en `pruebas/test_robusto.py`.

- Graves: una canción que no se podía medir dejaba sin mezclas a su género, y un voto a medias (corte de luz) dejaba al DJ sin mezclar.
- También: la música paraba si el motor moría, perder el parlante 6 s terminaba la fiesta, y agregar una carpeta borraba géneros importados.
- Las pruebas ignoraban la regla del salto de volumen. Ahora la exigen y las 8 técnicas de ese momento la cumplían.

## Falta

- La pregunta de los tres botones con el motor real: en la prueba real salió el aviso previo y el pedido se pudo mezclar, así que la pregunta solo se vio con el motor falso.
- Repetir la fiesta larga y rehacer el instalador: el actual no tiene la fusión, ni entrenar, ni guardar.
- La pantalla de entrenar con parlantes reales.
- Botones Energía, Base, Loop y Efecto que pide el plan para la ventana. Hoy están Mezclar ya, Muy buena, Buena, Mala, Guardar y el ritmo de la fiesta (tranquilo, normal, rápido).
- "Misma palabra" en una PC nueva: Whisper se instala a mano (`herramientas/whisper/`); el instalador no lo trae. Sin él, esa técnica no aparece y lo demás sigue igual.
- En la ventana, sin probar de verdad: descargar las mejoras, agregar música mientras suena otra y un cambio de canción mientras se hace un edit.
- Canciones de 3 tiempos (vals): se cuentan de 4 en 4, quedan como dudosas y solo se les permiten cortes y ecos.
- El instalador sobre una versión anterior en una carpeta con tildes: sin probar.
- Modelo 1 del plan: 36 canciones no alcanzan, memorizaría.
- La medida de "dos voces juntas" usa las capas de cada canción, no una separación de la mezcla final.

## Solo lo puede cerrar el usuario

1. Escuchar y votar la cuarta tanda y los tres edits. Desde ahora también se puede entrenar solo, con el botón de la ventana.
2. Probar la ventana con parlantes reales.
3. Instalar en otra PC, mejor una i5 sin tarjeta. El instalador no está firmado: Windows puede advertir.
4. Mezclas de VirtualDJ de las 20 parejas, para la prueba a ciegas (pasa con 60 de 100).
5. Más canciones: hacia 500, y de géneros nuevos.
6. Decidir si se publica como código abierto. Para vender siguen sin resolver los pesos de Demucs y SongFormer.
