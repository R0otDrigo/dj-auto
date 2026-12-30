# Estado

**Fase actual:** 3, programa con ventana. Todo lo del plan que no necesita oídos ni otra PC está hecho, salvo lo que dice "Falta".
La fase 0 pasó con 30 de 30 (`evaluacion/fase0_votos.json`). Las metas de oído de las fases 1 y 2 siguen abiertas: ver "Solo lo puede cerrar el usuario".

## Qué hay

- **Ventana** (`dj-auto app`): lo que suena, lo que sigue, pedidos por canción o género, Muy buena/Buena/Mala/No van juntas tras cada cambio, guardar una mezcla, avisos si un pedido no cabe o no combina, agregar música, hacer un edit, llevar la biblioteca a otra PC e instalar mejoras.
- **Modo en vivo** (F11): ondas de las dos canciones con su aguja, botones grandes y pedidos a mano. La animación del cambio se midió a 65 cuadros por segundo sin pantalla real; falta verla en un evento.
- **Linux** (`linux/dj-auto`): la misma ventana en un contenedor, sin instalar nada más que Podman. Usa la tarjeta NVIDIA si se arma su imagen (`linux/dj-auto gpu`); si no, el procesador. Medido el 29 de diciembre con 73 canciones reales: 20 s por canción contra 2 minutos, y una sesión muda de 200 s con un cambio y 0 cortes.
- **DJ continuo** (`dj` y `vivo`): elige, mezcla sin parar, atiende pedidos y aprende de cada voto en esta PC, sin internet.
- **10 técnicas**. La décima, del 29 de diciembre, es la caída en el uno: A se queda sin bombo ni bajo, sube la tensión y la base de B cae en su primer tiempo. Ese día también cambiaron el relevo de bases (un respiro sin bombo ni bajo entre los dos ritmos, si B puede llenarlo) y la fusión con la voz de A (su última palabra se repite como eco si hay lugar). Medido con 3 canciones reales y 6 parejas sintéticas: la caída cumplió las reglas en 6 de 6 y el relevo en 16 de 18; los 2 que no, por la voz. **Falta el oído: no tienen votos.**
- Nuevas el 24 de diciembre: fusión por pistas, fusión con la voz de A y relevo de bases (tempos lejanos). Siguen cambio de bajo, eco y salida,
  loop que se acorta, voz sobre ritmo, misma palabra (rara) e inventada. **Se quitaron el corte y el puente con eco**.
- **Entrenar** (botón de la ventana o `entrenar`): suenan solo los cambios, uno tras otro, y cada voto pasa al siguiente. Aquí prueba cosas nuevas; en la fiesta no.
- **Aprender de DJs** (`aprender`, o Lo que aprendió → Aprender de mezclas de DJs): lee mezclas de 1 a 3 horas en un solo archivo, encuentra y mide cada cambio, estén o no esas canciones en la biblioteca, y usa esos planes como ideas para sus fusiones.
- **Muy buena**: pesa el doble y deja el doble de hijos. **Guardar**: esa mezcla se repite igual y esas dos canciones van juntas más seguido. Se quitan desde "Lo que aprendió".
- **No van juntas** (botón, Ctrl+4, o `no van` en la consola): esas dos canciones no se vuelven a juntar solas, en ningún orden, ni en la fiesta ni al entrenar. Si no tenía voto, cuenta como mala, pero no le quita puntos al efecto. Si alguien pide una mientras suena la otra, avisa y pregunta. Se deshace en "Lo que aprendió".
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

## Fusión por pistas: cuatro tandas, 13 buenas de 20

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

Cuarta tanda (`entrenar-20261224-200829`): **4 buenas de 5**. La mala fue El Tiburón → La Bilirrubina, sin comentario. Comentarios de las buenas:

- Vivir Mi Vida → La Vida Es Un Carnaval: pidió que la voz de B se entienda mejor. Ahora las melodías bajan hasta 6 dB mientras B canta antes del cambio, si su voz no queda 4 dB sobre lo demás.
  En esa pareja la voz pasó de 1,0 a 2,7 dB sobre el resto, y en otra mezcla de la misma pareja de −2,5 a 2,7 dB. **Falta el oído.**
- Idilio → Nunca Es Suficiente: A es más movida que B y el ritmo cambia mucho, pero el cambio gustó. No se cambió nada: ya hay un factor `ambiente`.
- Wake Me Up → One More Time: el hit de B es cuando dice el título, y podría asomarse antes como preparación. Anotado, sin hacer.

- Antes de este cambio, la fusión cumplió en 25 de 30 intentos (10 parejas) y el relevo de bases en 5 de 6 (3 parejas). Lo que falla es sobre todo salsa y cumbia en vivo, por el pulso que se mueve.
- La corrección rescata mezclas de 22 a 27 ms y las deja en menos de 20.
- De 383 parejas al azar, 370 tienen alguna mezcla posible sin el corte ni el eco.

Edits en `salidas/edits/`: dembow (103 s), cumbia (101 s) y dembow con mezcla de géneros (130 s). Ninguna regla rota; separación máxima 15,1 ms.

## Aprender de mezclas de DJs: PARA, falta votar

El usuario puso 9 mezclas en `mezclas_dj/` (25 de diciembre de 2026): 5,8 horas en total, de 6 a 72 minutos cada una. Se leyeron en unos 19 minutos.

- Solo 7 trozos son de canciones de su biblioteca, así que con el método anterior no salió ningún cambio.
- Con el nuevo, que no necesita conocer las canciones: **134 cambios medidos y 58 enseñan**, porque las dos canciones suenan juntas. En los otros 76 una termina y la otra empieza, o la medida no es de fiar.
- Dos de las mezclas largas son casi todo canciones una tras otra, sin fundir. Las que más enseñan son otras cuatro. Una es de una orquesta en vivo y otra, de 6 minutos, no dio ningún cambio.
- Comprobación aparte en dos de ellas: en 9 de cada 10 cambios encontrados salta el tempo; a mitad de canción pasa en 1 a 3 de cada 10.
- Se descartan 15 cambios que parecían fundidos pero con tempos a más de 5 % uno del otro: así no se puede mezclar, la medida se equivocó.
- Con esos 58 como ideas, 8 de 9 fusiones de 3 parejas cumplieron las reglas; sin ellos, también 8 de 9. Cambiaron el plan de 5 de las 9.
- **No se sabe si con esto las fusiones gustan más.** Falta votar.

Cómo le fue al método nuevo donde se sabe la respuesta (tres sesiones de este programa, sin decirle qué canciones eran):

| Qué | Resultado |
| --- | --- |
| Cambios encontrados | 40 de 52, con 1 inventado |
| En qué compás cambian la batería y el bajo | exacto la mitad de las veces; a 2 compases o menos en 92 % y 85 % |
| Cuándo entra la melodía de B | a 1 compás o menos en 69 % |
| Cuándo sale la melodía de A | falla por 2 compases la mitad de las veces |
| Largo del cambio | unos 6 compases más corto de lo real: por eso no se copia |
| La voz | falla por 2 a 3 compases: no se guarda |

Lo que sigue es el método que sí conoce las canciones, medido con sesiones de este programa:

| Prueba | Canciones | Cambios medidos | Tiempo |
| --- | --- | --- | --- |
| Tres sesiones unidas, 24 min | 14 de 14 | 11 de 11 | 2,1 min, contando la primera vez de las 36 canciones |
| Fiesta de 72 min | 32 de 32 | 30 de 31 | 3,3 min |
| 25 min de esa fiesta, 3 % más rápidos y agudos, con una voz encima, comprimidos y a 128 kbps | 10 de 11 | 9 de 10 | 1 min |

- Error del inicio en la fiesta: 0,3 s la mitad de las veces y hasta 4,6 s en 9 de cada 10. En la versión difícil, 4,6 s y 13,6 s.
- Error del largo del puente en la fiesta: 4,4 s la mitad de las veces y hasta 10 s en 9 de cada 10; suele quedar corto. En la difícil, 6,7 s y 19 s. Sirve para saber cómo son los puentes en conjunto, no para copiar uno exacto.
- Ningún cambio inventado en las tres. RAM: hasta 4,1 GB.
- En el programa empaquetado, sin tarjeta: 3 canciones y 2 cambios de una mezcla de 3,7 min en 64 s, con 1,7 GB. Eran fundidos de 10 s y midió 19 y 14,5 s: ahí el puente salió largo. Una mezcla de una hora sin tarjeta puede tardar bastante; no se midió.
- Si falta el separador de instrumentos, avisa y no descarga nada por su cuenta.
- El `sale` de la melodía de A se mide unos 2 compases antes de tiempo.
- Con esos planes como guía, 11 de 12 fusiones de 4 parejas cumplieron las reglas; sin ellos, 9 de 12. **Eso no dice si gustan más.**
- Qué cambia: los planes de fusión (dos padres de DJ por cada cuatro votados, con la mitad del peso), el largo del puente desde 20 cambios medidos, y los géneros que se juntan mientras no haya 4 votos.
- Si falta una de las dos canciones, usa el método nuevo. Al terminar dice en qué minutos sonó algo que no conoce, para saber qué música agregar.
- Meta acordada para eventos: 8 buenas de cada 10 en 50 votos seguidos y una fiesta de 5 horas sin fallas. Para 5 horas faltan unas 100 canciones.

## La primera fiesta de verdad: 3 buenas de 11 (25 de diciembre)

Sesión `vivo-20261225-012301`, votada con la ventana mientras sonaba. Fusiones: 3 de 5. Todo lo demás: 0 de 6.

| Queja | Causa medida | Cambio |
| --- | --- | --- |
| La voz de la que entra suena deformada (relevo de bases) | Error del programa: B quedaba sola al tempo de A, hasta 24 % fuera del suyo en la prueba, y tardaba 32 beats en volver. Ninguna medida lo miraba | B suena a su propio tempo desde que queda sola |
| Cambios forzados | Saltaba entre tempos muy distintos, hasta 32 %. De los votos: con más de 8 % gustaron 6 de 23; con menos, 69 de 127 | El salto de tempo resta puntos, y uno de más de 16 % es el último recurso: antes se busca una salida mejor en toda la canción |
| No basta con superponer; los loops ayudan poco | En la fiesta el loop competía de igual a igual | Fundir los instrumentos suma puntos frente a loops y saltos |
| Volumen que brinca | Con 6 dB o más: 0 buenas de 4 | Resta puntos desde 5 dB |

- Primera opción para cada una de las 36 canciones, sin armar audio: con salto de más de 8 %, de 6 a 3. Las que quedan salen de canciones que van solas en su género (Vete a 129, Abusadora a 155).
- Los cambios malos de esa sesión, repetidos con lo que ya había sonado: Motor y Motivo ya no salta a Vete (32 %, loop), va a Cariñito (0 %, fusión). Vete se funde con Chacalón (14 %) en vez de saltar.
- En un pedido cuenta lo que tarda la canción en quedar al frente, con puente y todo: a igual espera gana la fusión; si obliga a esperar medio minuto más, entra lo más rápido.
- Si lo pedido (una canción, o todo un género) queda a más de 16 %, se avisa y se ofrece una puente. Si la quieren igual, sigue saliendo un loop o un relevo: no hay mucho más de donde elegir.
- Se probó si las notas que no se llevan separan las malas: no (19 de 37 en los dos grupos). Tampoco ninguna medida del audio ya armado superó al azar. Por eso no se usan.
- **Falta escucharlo.** Todo esto se decidió con 11 votos nuevos y 139 anteriores: es una pista, no una prueba.

## El oficio: comparar cada mezcla con la de un DJ (25 de diciembre)

El usuario dijo que las mezclas todavía suenan feas y pidió aprender mejor de sus 9 mixes. Antes solo se copiaba en qué compás cambia cada instrumento.
Ahora de cada uno de los 134 cambios se guardan 24 medidas de cómo suena, y lo que arma el programa se compara con ellas. La explicación completa está en `COMO_FUNCIONA.md`.

| Qué hacen los DJs | Medido en sus mixes | Qué cambió aquí |
| --- | --- | --- |
| Igualan el tempo | La mitad de los cambios mueve 0,6 % o menos; al azar, 7,2 % | El oficio cuenta el salto de tempo entre lo que compara |
| Eligen la canción por tempo | En un mix no visto, la elegida le gana al 73 % de las otras solo por eso. Notas, timbre y fuerza no suman nada | El oficio pesa al elegir canción y punto de corte |
| El bajo de A calla un momento antes | 63 % de los cambios. Votos: 68 % de las buenas y 39 % de las malas | La fusión sortea callarlo medio compás, uno o nada |

Cuánto acierta el oficio, sin haber visto los votos (0,50 es azar):

| Medida | Votos | Acierto | Buenas en el tercio mejor, medio y peor |
| --- | --- | --- | --- |
| Con la mezcla armada | 93 | 0,65 | 65, 55 y 32 % |
| Estimado antes de armarla | 140 | 0,60 | 61, 50 y 46 % |
| Estimado, solo en los votos que no se miraron al diseñarlo | 47 | 0,52 | 60, 53 y 53 % |

**La última fila manda: no está probado que ayude con votos nuevos.** Hay que repetirla cuando haya 50 votos más.

Los mismos 6 cambios reales con y sin lo nuevo (Reggaetón 2, Bachata, Electrónica, Salsa y Cumbia, cada uno dentro de su género):

| | Antes | Ahora |
| --- | --- | --- |
| Oficio, medido sobre el audio ya terminado | 0,57 | 0,86 |
| Salto de tempo promedio | 3,2 % | 3,0 % |
| Separación de los golpes | 12,8 ms | 10,8 ms |
| Respeto del momento hit | 0,76 | 0,73 |
| Fusiones | 6 de 6 | 6 de 6 |

- En 4 de los 6 eligió otra canción u otro punto de corte. En Rakata dejó Gasolina, donde la batería y la fuerza saltaban de golpe (0,22), por Dile (0,98).
- Que el oficio suba era de esperar, porque ahora se elige buscándolo. **No prueba que suene mejor: falta el oído.**
- Medir las capas sueltas da lo mismo que separar el audio final (diferencia media 0,02). Preparar un cambio tardó de 21 a 41 s; antes, de 27 a 67 s en los mismos casos, con otras pruebas corriendo a la vez.

## Dónde entra B: el ancla de DJustify (26 de diciembre)

El usuario pidió buscar un repositorio abierto que mezclara mejor. Ninguno lo hace con esta música. El más serio, DJustify (MIT, solo pop), dice que casi toda su ventaja sale del punto de cambio.
Se copió su forma de elegirlo, sin su modelo de lenguaje: donde coinciden fin de frase, borde de sección, acordes, entrada de graves y borde de la voz. Detalle en `COMO_FUNCIONA.md`.

En los 125 votos que guardan dónde cortó cada mezcla (0,50 es azar):

| Dónde se mide | Acierto | p |
| --- | --- | --- |
| Salida de A y entrada de B, como se planeó | 0,58 | 0,11 |
| Solo la entrada de B | 0,61 | 0,03 |
| Solo la salida de A | 0,50 | 0,90 |

- Se usa solo en la entrada de B, con peso 0,2. Sus números vienen de DJustify sin ajustarlos a los votos. Lo que sí salió de los votos es dejar fuera la salida de A, que ya cuidan la frase cantada y el hit.
- Suma a lo que había: frase y hit juntos aciertan 0,54 en 90 votos; con el ancla, 0,58. El ancla y el hit no se parecen (relación 0,0).
- Los 18 votos de entrenar del 25 no guardan dónde cortó, así que no entran. Desde ahora cada voto guarda su ancla, y el modelo del gusto puede subirla o bajarla.

Los mismos 10 cambios reales con y sin el ancla, con el mismo código y la misma semilla:

| | Sin ancla | Con ancla |
| --- | --- | --- |
| B entra donde coinciden 2 señales o más | 4 de 10 | 8 de 10 |
| Respeto del momento hit | 0,80 | 0,70 |
| Oficio estimado | 0,78 | 0,65 |
| Separación de los golpes | 12,5 ms | 12,5 ms |

- Cambió el punto de entrada o la canción en 5 de 10 (otra canción en 2). En Rakata cambió solo la técnica, por el sorteo.
- En Hawái pasó de Dile a Karol G y el oficio subió. En 17 Años, Propuesta y Suavemente el oficio bajó.
- **Tiene un costo: en el papel bajan el hit y el oficio.** En los votos el hit casi no separa buenas de malas, y el ancla sí. Decide el oído.

## Votos del 26 y la frase cortada

El 26 en la mañana llegaron 20 votos de entrenar, 10 buenos y 10 malos, ya con el ancla guardada. Con los 18 del 25 son 38: 18 buenos y 20 malos. Qué tanto separa cada medida buenas de malas (0,50 es azar):

| Medida | 20 votos del 26 | 38 votos |
| --- | --- | --- |
| Ancla | 0,53 | |
| Oficio | 0,21, al revés (p 0,03) | 0,47 |
| Respeto del hit | 0,36 | 0,46 |
| Frase, en el papel | | 0,53 |
| Ambiente | | 0,62 |
| Batería que llega | | 0,65 (p 0,11) |

- Ninguna medida hecha a mano separa los votos nuevos. El oficio, que el 25 daba 0,77 con 18 votos, ya no: hoy no está probado que ayude.
- Lo que sí cambia es la técnica. En los 38: fusión con la voz de A 5 de 6, eco y salida 5 de 6, fusión por pistas 3 de 4; inventada 1 de 5, cambio de bajo 2 de 6, relevo de bases 1 de 4, voz sobre ritmo 1 de 4, misma palabra 0 de 2.
- También cambia el par de géneros: mismo género 12 buenas de 16, géneros distintos 6 de 22. Cumbia con salsa, 3 de 10. Eso ya lo aprende `estilos.py`: con todos sus votos (6 buenas de 14) esa pareja queda en 0,41 y se elige menos.
- Los 3 comentarios nuevos dicen lo mismo con otras palabras: la frase cantada se corta antes de terminar. De los 101 anteriores, 27 hablan de algún corte (pocos dicen que de la voz) y 30 de perder el hit o el coro.

En los 125 votos viejos, la frase medida en la canción, por beats, no separó buenas de malas: salida limpia 57 % buenas, cortada 52 %, con el arranque de la frase siguiente callado 64 %. Los segundos de silencio de la voz alrededor del corte dieron entre 0,43 y 0,50.
Esa forma de medir no ve dónde se apaga la voz dentro de un puente, y cada respiración partía la frase. Por eso ahora se mide en lo que suena (detalle en `COMO_FUNCIONA.md`).

Las mismas uniones de entrenar, armadas de verdad (semillas 11 y 12):

| | Sin la regla | Con la regla de 1 s |
| --- | --- | --- |
| Uniones que salieron | 14 de 16 | 14 de 16 |
| Cortan una frase más de 1 s | 6 (A en 5, B en 4) | 0 (la peor, 0,83 s) |
| Tiempo para armarlas | 85 s | 146 s |

- Sin la regla cortaban voz sobre ritmo (2 de 2), misma palabra (2 de 2) y 2 de 3 fusiones con la voz de A. Sin la regla, misma palabra no encontró pareja 2 veces; con ella, voz sobre ritmo.
- El tiempo cambia entre corridas: sin la regla de 85 a 114 s, con la regla de 146 a 179 s. Cada unión tarda de 4 a 7 s más.
- El relevo de bases cortaba 8,8 s y 5,8 s. Ahora A calla donde termina su frase como se oye, y no corta.
- La primera versión de la medida tomaba por frase cortada el eco de la última palabra de A cuando caía sobre su frase siguiente. Lo encontró la prueba de las técnicas.
- Cada voto guarda desde ahora las dos medidas. **El límite de 1 s no salió de votos**: falta oírlo y medirlo.

## Votos de la tarde del 26: la regla ya en uso

Llegaron 26 votos de entrenar, todos con la regla de la frase cortada: 15 buenos (uno muy bueno) y 11 malos. Antes de la regla fueron 18 de 38. La diferencia no está probada (p 0,45). Sin contar el relevo de bases, 15 de 20 contra 17 de 34 (p 0,09).

- En 24 de las 26 no se cortó ninguna frase. En la otra, A perdió 0,82 s y B entró con 0,63 s ya cantados, y se votó buena. Ningún comentario dice que se corte la voz. Como casi todas dan 0, todavía no se puede saber con votos si 1 s es el límite justo.
- El relevo de bases salió 0 de 6 (3 de 14 en total). El problema no es solo la técnica. Con más de 14,5 % de diferencia de tempo gustaron 3 de 20 uniones, de cualquier técnica, y hasta 4 % gustaron 88 de 151. En los 224 votos, el salto de tempo es la medida que más separa (0,40, p 0,009).
- La fiesta ya evita esos saltos: busca canciones puente y castiga el salto de tempo. Entrenar ya elige menos el relevo (6 % de las veces), porque se le acabaron los votos de curiosidad y su gusto bajó a 0,33.
- El tempo del relevo sigue sin cambiar de a poco. Para eso habría que estirar a B, y la queja del 25 (la voz de B sonaba deformada estando estirada) tiene una prueba que lo impide.
- Los 9 comentarios, con otras palabras: 3 dicen que con dos tempos se pierde el ritmo o que el cambio de tempo es brusco; 3 piden que B empiece en el inicio de su frase, una antes de su momento fuerte; 1 pide una parte de B con más movimiento; 1 dice que se cortó el hit de A; 1 dice que estuvo bien aunque la entrada podía ser mejor.
- Dónde entra B, en 125 votos viejos con reporte: cuando B queda al frente justo en su hit, gustaron 32 de 46 (70 %); de 4 a 8 compases antes, 8 de 22 (36 %). Por eso no se cambió. Durante el puente B ya suena con lo que viene antes de su hit.

| Medida | 26 votos nuevos | Todos los que la tienen |
| --- | --- | --- |
| Ancla | 0,75 (p 0,03); sin el relevo, 0,71 | 0,66 en 46 (p 0,05) |
| Oficio | 0,59 | 0,58 en 162 (p 0,09); 0,50 en los 64 últimos |
| Batería con que llega B | 0,74 (p 0,05) | 0,50 en 224 |
| Salto de tempo | | 0,40 en 224 (p 0,009): más salto, peor |
| Respeto del hit | 0,50 | 0,48 en 64 |

- El ancla sigue separando y ya tiene 46 votos, así que se queda con su peso.
- La batería parecía separar en los últimos 64 votos, pero en los 224 da 0,50. No se usa.
- Con estos votos no se cambió nada del motor.

## Aprendizaje

- 150 votos, 75 buenos. Por técnica, hasta el 24 de diciembre: Fusión por pistas 6 de 10, fusión con la voz de A 1 de 3, relevo de bases 2 de 3, inventada 14 de 22, loop 16 de 29, voz sobre ritmo 9 de 22, corte 8 de 20, eco 8 de 13, cambio de bajo 9 de 16, puente con eco 0 de 2.
- Mismo género 63 de 115 (55 %), géneros distintos 10 de 25 (40 %).
- Examen con 116 votos no vistos: acierta 54 %, y el promedio por técnica 53 %. El freno se eligió con esos mismos votos, así que el número real puede ser menor. **Todavía casi no predice el gusto.**
- El costo no crece: se rehace en unos 0,04 s aunque haya 5.000 votos.
- Aprende a elegir y a combinar piezas. No programa piezas nuevas.
- Quien baja el programa empieza con las 209 mezclas votadas hasta el 26 de diciembre (`motor/base_votos.jsonl`; antes eran 140). Lo pidió el usuario el 26. Quedaron fuera 5 votos de parejas marcadas "no van juntas". Sus votos se suman y se quedan en su PC. Lo aprendido de las mezclas de DJs no viaja.
- Se buscó si algo medible dice que dos canciones van a gustar juntas (147 votos, 59 parejas, 25 de diciembre). Tempo, tono, energía, brillo, volumen, patrón y género dieron entre 0,46 y 0,53, y cómo les fue antes a esas mismas dos canciones, 0,51 (azar: 0,50). Por eso lo dice la persona con un botón, y el programa **no adivina** parejas parecidas a las marcadas.
- 20 parejas reservadas en `evaluacion/parejas_prueba.json`: sus votos se guardan y no enseñan.

## Medido

Pruebas: 356 de 356 pasan (26 de diciembre de 2026).

El instalador de `salidas/instalador/` (26 de diciembre, 16:02) trae todo, con el ancla y la regla de la frase cortada, y los 209 votos de base. No trae los comentarios ni las medidas de las 9 mezclas: se quedan en esta PC. En esta PC no hace falta: se abre con el acceso directo "DJ AUTO" del Escritorio, que usa la tarjeta, las 36 canciones y todos los votos.

| Medida | `potente` | `basico` aproximado (4 núcleos, sin GPU) | Meta `basico` |
| --- | --- | --- | --- |
| Cálculo por cambio en una sesión | 25 a 32 s con la PC libre | sesión de 4 min: 47 s de trabajo en total | menos de 30 s |
| RAM en la fiesta | hasta unos 3,8 GB | 2,1 GB | menos de 4 GB |
| Preparar una canción para la fiesta | 16 a 46 s, con 4 núcleos | unos 200 s | menos de 300 s |
| Ruta con 500 canciones simuladas | menos de 2 s | no medido | |

- Es un Core Ultra 9 limitado: una i5 real será más lenta.
- SongFormer sin tarjeta pide 8,8 GB de RAM. En una PC más chica los coros quedan estimados.
- Motor del programa empaquetado, sin tarjeta y mudo: importa 3 canciones, toca, pausa, atiende un pedido, cambia y guarda el voto. 0 cortes en 1,7 min, 28 s para preparar un cambio, 2,1 GB de RAM y cierre en 3,3 s.
- Instalador del 26 de diciembre (16:02, 293 MB, 3,9 min), con el ancla, la regla de la frase cortada y los 209 votos de base: pasó la revisión de que no lleva nada personal, pero no se volvió a ensayar entero. El del 25 (22:30) se ensayó como en otra PC, sin tarjeta y mudo: motor listo en 3,3 s, entrenar suena a los 17,6 s, primer cambio de la fiesta listo a los 20 s, 0 cortes, 2,4 GB de RAM y cierre en 3,2 s. En ese ensayo no se probó votar ni leer una mezcla de DJ. **Falta instalarlo de verdad con doble clic**; uno anterior sí se instaló.
- Entrenar con el motor real y mudo, 110 s: primera unión a los 15 s, 0 cortes, 4 GB de RAM. Armar cada unión tarda de 7 a 27 s, menos de lo que dura escucharla.
- Biblioteca vacía aparte, con canciones reales: la primera lista a los 26 s, tres a los 60 s y diez a los 256 s. Después las cuatro pistas se empezaron a leer y guardar a la vez: de 3,8 a 1,1 s al guardar y de 1,2 a 0,4 s al leer.
- Los coros y la letra de 2 canciones tardaron 81 s, contando abrir los modelos. Falta medir una tanda completa de 10.
- Un archivo dañado se avisa y la próxima vez va al final, para que no atasque a las demás.
- Fiesta larga con el motor, sin sonido (24 de diciembre): 72 min de música, 31 cambios, los 4 pedidos atendidos, RAM estable entre 2,1 y 2,8 GB. Preparar un cambio: 24 s típico y 75 s el peor, menos de lo que dura una canción. Una vez usó la salida de emergencia, al salir de Llorarás. Eso fue antes del cambio que sigue.
- Cuando una canción no tiene pulso claro, ahora prueba con otra canción antes de insistir con la misma: de 10 intentos perdidos a 5 en la prueba que lo imita. Lo descubrió esa prueba, que falló al llegar los votos de la cuarta tanda.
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

- En otra PC el oficio empieza apagado: el instalador no lleva las medidas de los mixes, porque el usuario pidió no repartir lo que se entrene después de los 140 votos. Se enciende al leer allá 40 cambios de DJ (Lo que aprendió → Aprender de mezclas de DJs). El 25 de diciembre confirmó que las medidas de los mixes tampoco viajan: solo en su PC.
- El oficio: 0,58 en 162 votos y 0,50 en los 64 últimos. Volver a medirlo con unos 50 votos más antes de tocar su peso.
- El ancla ya separa en 46 votos (0,66). Falta ver si el hit y el oficio que pierde se notan al oído.
- La frase cortada: en 26 votos con la regla casi todas dieron 0 y nadie se quejó de la voz cortada. El límite de 1 s sigue sin salir de votos.
- Los saltos de tempo grandes gustan poco con cualquier técnica (3 de 20). Falta una forma de unir tempos lejanos que no estire la voz de B.
- La pregunta de los tres botones con el motor real: en la prueba real salió el aviso previo y el pedido se pudo mezclar, así que la pregunta solo se vio con el motor falso.
- La pantalla de entrenar con parlantes reales.
- Botones Energía, Base, Loop y Efecto que pide el plan para la ventana. Hoy están Mezclar ya, Muy buena, Buena, Mala, No van juntas, Guardar y el ritmo de la fiesta (tranquilo, normal, rápido).
- "Misma palabra" en una PC nueva: Whisper se instala a mano (`herramientas/whisper/`); el instalador no lo trae. Sin él, esa técnica no aparece y lo demás sigue igual.
- En la ventana, sin probar de verdad: descargar las mejoras, agregar música mientras suena otra y un cambio de canción mientras se hace un edit.
- Canciones de 3 tiempos (vals): se cuentan de 4 en 4, quedan como dudosas y solo se les permiten cortes y ecos.
- El instalador sobre una versión anterior en una carpeta con tildes: sin probar.
- Modelo 1 del plan: 36 canciones no alcanzan, memorizaría.
- La medida de "dos voces juntas" usa las capas de cada canción, no una separación de la mezcla final.

## Solo lo puede cerrar el usuario

1. Votar unas 50 uniones con el botón Entrenar. Escuchar los tres edits.
2. Probar la ventana con parlantes reales.
3. Instalar en otra PC, mejor una i5 sin tarjeta. El instalador no está firmado: Windows puede advertir.
4. Mezclas de VirtualDJ de las 20 parejas, para la prueba a ciegas (pasa con 60 de 100).
5. Más canciones: hacia 500, y de géneros nuevos.
6. Decidir cuándo el repositorio pasa a público. Licencia elegida: PolyForm Noncommercial, que no deja venderlo. Para que lo venda el propio autor siguen sin resolver los pesos de Demucs y SongFormer.
