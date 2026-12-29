# Cómo funciona DJ AUTO por dentro

Qué hace el programa con cada canción, con qué matemática decide y de dónde aprende. Todo corre en la PC. Los números ajustables están en `config.yaml`.

## 1. Escuchar una canción

| Paso | Qué obtiene | Con qué |
|---|---|---|
| Pulso | Cada beat, con su segundo exacto | Beat This!, una red neuronal que da una probabilidad de beat cada 20 ms |
| Compás | Cuál es el "uno" | Viterbi, sobre la cuenta 1-2-3-4 |
| Instrumentos | Batería, bajo, melodía y voz por separado | Demucs, una red que separa el sonido |
| Notas | Las 12 notas por beat, el tono y los acordes | Transformada Q constante y correlación con el perfil de cada tono |
| Ritmo | El dibujo de golpes en cada cuarto de beat | Transformada de Fourier y cuánto sube la energía en cada banda |
| Partes | Coros, estrofas, instrumentales | SongFormer; sin él, una matriz de autosimilitud |

La red del pulso a veces se equivoca, así que no se le cree beat por beat. Se busca el camino completo que más convence, con programación dinámica:

    puntaje(t) = p(t) + máx sobre d de [ puntaje(t − d) − rigidez · ln(d / periodo)² ]

`p(t)` es la probabilidad de beat y `d` la distancia al anterior. El logaritmo castiga igual ir al doble que ir a la mitad. Después, un modelo oculto de Markov decide la cuenta 1-2-3-4 de toda la canción: cada beat avanza un número, y saltarse la cuenta cuesta caro. Por eso un golpe raro no mueve el "uno".

Para hallar el momento hit sin SongFormer se compara cada compás con todos los demás. Un coro se repite, así que aparece como una diagonal fuerte en esa matriz.

## 2. Comparar dos canciones

Cada canción se parte en fragmentos de 8 beats. Si A tiene 150 y B 150, hay 22 500 uniones posibles, y a todas se les pone nota a la vez con matrices:

- **Ritmo:** `0,6 · coseno(dibujo A, dibujo B) + 0,4 · exp(−(Δtempo / 0,05)²)`. Con 5 % de diferencia, la segunda parte ya cayó a un tercio.
- **Armonía:** `0,6 · coseno(notas A, notas B) + 0,4 · cercanía en el círculo de quintas`. Si ayuda, B se transpone hasta 2 semitonos.
- **Energía y ambiente:** diferencia de volumen percibido (LUFS), de brillo y de golpe de batería.
- **Voz:** cuánto se pisarían los dos cantantes.
- **Hit:** que A salga con su momento completo y B entre en el suyo.
- **Oficio:** cuánto se parece la unión a los cambios de los DJs (punto 5).
- **Ancla:** que B entre donde varias señales de su canción coinciden en que algo empieza (abajo).

La nota de cada unión es el promedio de todo eso con los pesos de `config.yaml`.

El ancla viene de DJustify (2026, licencia MIT). En su prueba con 103 personas, casi toda su ventaja salía de elegir bien el punto de cambio. Se ponen cinco capas en una sola línea de tiempo:

1. **Fin de frase:** la voz calla al menos un cuarto de beat y la nota siguiente llega más de 1,5 beats después de la última. Como aquí no hay notas sueltas, la última sílaba de cada tramo cantado se toma de medio beat. El punto se lleva al beat siguiente.
2. **Borde de sección**, según el modelo de estructura.
3. **Acordes:** vuelve a empezar la vuelta que más se repite (de 4 u 8 medios compases), o cambia el acorde después de 6 s quieto.
4. **Graves:** entra la batería o el bajo después de 1,2 s callado y suena al menos 1 s. "Suena" es estar a menos de 12 dB de su nivel típico (percentil 75).
5. **Borde de la voz:** empieza o termina un tramo cantado.

Lo que cae a menos de 0,6 beat es un mismo punto. Su valor es `mín(capas, 3) / 3`, y la mitad si está a un beat. Cada canción tiene unos 30 puntos con dos capas o más, y calcularlos tarda 12 ms. Solo cuenta donde entra B: en los votos, la salida de A no mostró ninguna diferencia (punto 7).

## 3. Armar la mezcla

En la fusión por pistas se arma un puente de 8 a 16 compases. Un plan dice en qué compás cambia de dueño cada instrumento. Se inventan 600 planes para cada unión y se elige uno calculando cómo quedaría la energía compás por compás: que nada caiga de golpe, que no choquen las notas y que no quede un rato largo sin voz. La mitad de los planes son hijos, con pequeños cambios, de los que votaste como buenos: es un algoritmo evolutivo.

El tempo pasa de una canción a la otra en escala logarítmica, para que cada beat cambie en la misma proporción:

    beat(n) = beatA · (beatB / beatA) ^ avance(n)

Cuando los tempos están muy lejos (relevo de bases), los dos ritmos no pueden sonar juntos. Si la melodía y la percusión aguda de B alcanzan para llenarlo, entre una base y la otra queda un respiro de 1 o 2 compases sin bombo ni bajo: la percusión aguda de B enseña el tempo nuevo y su bombo cae al empezar una frase. Si no alcanzan, una base releva a la otra en el mismo golpe. Si las notas de las dos chocan, sus melodías solo se cruzan un compás.

En la fusión con la voz de A, su última palabra se repite como eco si quedan al menos 2 beats libres antes de que cante B y antes de otra frase de A.

En la caída en el uno, A pierde el bombo y el bajo 8 beats antes (4, si con 8 quedaría vacío), sube un ruido suave y la base completa de B cae en su primer tiempo. La percusión aguda y la melodía de A se apagan después, debajo de B: no es un corte. Es nueva y todavía no tiene votos.

Signalsmith Stretch cambia la velocidad sin cambiar el tono. Las uniones se deslizan unos milisegundos hasta que las dos ondas calzan, y así no suena un clic.

## 4. Medir y elegir

Lo armado se vuelve a escuchar. Se rechaza si los beats quedan a más de 20 ms, si hay dos voces o dos bajos a la vez, si el volumen salta, si queda un hueco, si satura o si una frase cantada se corta a medias. Si solo falla el ritmo, el programa lo corrige y mide otra vez.

La frase cortada se mide en lo armado. Cada técnica entrega también la voz de cada canción sin apagar. Se comparan, cada 10 ms, esa voz y la que de verdad suena: si suena 12 dB o más por debajo, ya no se oye.
Las frases se juntan como las oye una persona (regla de DJustify): una frase termina si la voz calla un cuarto de beat y la nota siguiente llega más de 1,5 beats después de la última. Una respiración no la parte.

- A: segundos que le faltaban a una frase que se oía cuando se apagó.
- B: segundos que una frase ya llevaba cantados cuando empezó a oírse.
- Una frase que no se oye nunca no cuenta: callarla entera es lo que se busca.
- Un roce de menos de 0,08 s no es oír la frase (lo mismo que se usa para detectar la voz). Pasa cuando el eco de la última palabra de A cae en el arranque de su frase siguiente.

Si cualquiera de los dos pasa de 1 s (`frase_cortada_s`), la mezcla se rechaza y el motor prueba otra.

En el relevo de bases, donde A se calla y B tarda en cantar, A elige dónde callar con estas mismas frases. En las otras fusiones puede callar en una pausa corta entre dos líneas, porque B canta enseguida.

Entre las que pasan hay un sorteo con ventaja para la mejor. No es al azar parejo ni gana siempre la misma:

    probabilidad ∝ exp(nota / 0,05)

Con 0,05 puntos menos, una mezcla sale 2,7 veces menos. Con 0,15 menos, 20 veces menos.

## 5. Aprender de los DJs

Un archivo de una o más horas se escucha entero y se separa por instrumentos. Un cambio de canción se nota porque lo que viene no se parece a nada de los últimos 96 beats. Para saber de quién es cada instrumento durante el cambio se resuelve, compás por compás, cuánto hay de cada canción:

    sonido ≈ x · A + y · B,   con x, y ≥ 0

De cada cambio se guardan 24 medidas de cómo suena: si baja la fuerza, si la batería cambia de nivel, si el bajo suelta antes, cuánto se mueve el pulso. Con ellas se sabe qué es normal en un DJ:

    rareza = promedio de |medida − mediana| / rango intercuartil

La nota de oficio es la parte de los cambios de DJ que son más raros que la mezcla del programa. Si 80 de cada 100 son más raros, la nota es 0,80.

De los 134 cambios que hay en los 9 mixes salió esto:

- **Los DJs igualan el tempo.** En la mitad de sus cambios se mueve 0,6 % o menos. En parejas al azar de los mismos mixes, 7,2 %.
- **Eligen por tempo.** En un mix que el modelo nunca vio, la canción que eligió el DJ le gana al 73 % de las otras solo por el tempo. Agregar notas, timbre o fuerza no mejora ese número.
- **El bajo suelta.** En 63 de cada 100 cambios se apaga antes de que entre el otro. Igual en el 68 % de las mezclas votadas buenas, y solo en el 39 % de las malas.

## 6. Aprender de los votos

- **Modelo del gusto:** regresión logística con freno (regularización L2). Se examina sola: predice cada sesión solo con votos anteriores, y solo influye en la medida en que le gane a no opinar.
- **Recetas y planes:** los votados buenos son padres de los siguientes; de los malos se aleja.
- **Efectos:** muestreo de Thompson. Cada opción tiene una distribución Beta con sus votos buenos y malos; se sortea un valor de cada una y gana el mayor. Así prueba más lo que gusta sin dejar de probar el resto.
- **"No van juntas":** esa pareja no vuelve a salir y la técnica no carga con la culpa.

## 7. Qué tan bien acierta hoy

Un número de 0,50 es adivinar y 1,00 es acertar siempre. Mide si una mezcla votada buena recibe más nota que una mala.

| Criterio | Votos | Acierto |
|---|---|---|
| Puntaje anterior completo | 140 | 0,62 |
| Oficio de los DJs, con la mezcla ya armada | 93 | 0,65 |
| Los dos juntos | 93 | 0,69 |
| Oficio de los DJs, antes de armarla | 140 | 0,60 |
| Lo mismo, solo en votos que nunca se miraron al diseñarlo | 47 | 0,52 |
| Ancla, en la salida de A y la entrada de B | 125 | 0,58 |
| Ancla, solo donde entra B | 125 | 0,61 |
| Ancla, solo donde sale A | 125 | 0,50 |

El oficio de los DJs no usa los votos, así que puede compararse con ellos. La última fila dice que la ayuda es modesta y que faltan votos para estar seguros. Ninguna de estas medidas reemplaza escuchar.
