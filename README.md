# DJ AUTO

DJ AUTO mezcla tu música como un DJ, en tu propia PC con Windows. No usa la nube, no pide cuenta y no necesita servicios de pago.

![La ventana de DJ AUTO, con canciones de ejemplo](docs/ventana.png)

Primero separa cada canción en batería, bajo, melodía y voz. Después compara los fragmentos de una con los de la otra y arma un puente donde las dos suenan juntas
sobre la misma base, mientras el tempo pasa poco a poco de la primera a la segunda.

## Qué puedes hacer

- Dejarlo mezclando solo y pedirle canciones o géneros mientras suena. Si un pedido no combina con lo que está sonando, te avisa y te da opciones.
- Calificar cada mezcla. Tus votos cambian lo que elige después.
- Darle mezclas de DJs en un solo archivo. Mide cómo pasa el DJ de una canción a otra, aunque no las tengas, y guarda esas medidas, nunca el audio.
- Agregar música por tandas o por género. Cada canción se puede tocar apenas está lista, sin esperar a las demás.
- Juntar varias canciones sobre un solo ritmo, o llevar tu biblioteca ya analizada a otra PC.

Usa nueve técnicas, entre ellas la fusión por pistas, el cambio de bajo y la voz de una canción sobre el ritmo de otra. También inventa recetas para cada pareja.

## Cómo funciona

1. Beat This! encuentra los golpes y Demucs separa los instrumentos. Si instalas SongFormer, también ubica mejor los coros.
2. El programa compara cada fragmento de las dos canciones por ritmo, armonía, frase, energía y voz, y busca que no se pierda la parte más conocida de ninguna.
3. Si dos canciones no combinan, toca "No van juntas": no las vuelve a juntar solo y no culpa al efecto. Se puede deshacer.
4. Cada técnica propone sus puentes. La fusión sortea 600 planes por pareja y elige uno con lo que aprendió de los votos.
5. Antes de que suene, mide el resultado: golpes desalineados, voces encimadas, ratos vacíos u opacos y saltos de volumen. Si algo pasa los límites de `config.yaml`, prueba otra mezcla.
6. Mientras un proceso toca la música, otro calcula el cambio que sigue.

Está hecho con Python 3.12, PyTorch, PySide6, FFmpeg y Signalsmith Stretch.

## La matemática, con una unión real

Las cuatro imágenes salen de una unión que armó el programa: una fusión por pistas de 8 compases entre dos reggaetones, uno a 94 BPM y otro a 96. No pongo los nombres de las canciones. Las dibujó un script aparte; el programa no las necesita.

### Dónde se unen

![Las ondas de A, de B y de la mezcla durante el puente](docs/union_ondas.png)

La zona gris es el puente: unos 20 s en los que suenan las dos. B empieza casi sin oírse, solo con sus platillos. A termina su frase en el compás 2, la melodía de B entra en el 3, su batería toma el relevo en el 5 y su bajo en el 7. En el 9, B queda al frente.

### Cada instrumento cambia de dueño en su compás

![Batería, bajo, melodía y voz de cada canción, en decibeles](docs/union_capas.png)

Cada curva es el volumen de un instrumento, medido cada cuarto de segundo:

$$L = 20\log_{10}\sqrt{\frac{1}{N}\sum_{i=1}^{N} x_i^2}\quad\text{dB}$$

Las dos voces no suenan juntas: la de A calla a los 9 s y la de B entra a los 10,5 s. La imagen también muestra un defecto. El bajo de A se va a los 17,8 s y el de B casi no se oye hasta los 25 s: son unos 7 s con poco grave, y las medidas del programa no lo marcaron.

### Los golpes caen juntos

![Los golpes de batería de A y de B alrededor del relevo, con sus beats medidos](docs/union_golpes.png)

Para encontrar los beats, la red Beat This! da cada 20 ms una probabilidad $p(t)$ de que haya un golpe. No se le cree golpe por golpe: se busca el camino entero que más convence, con programación dinámica:

$$D(t) = p(t) + \max_{d}\left[D(t-d) - \lambda\,\ln^2\frac{d}{T}\right]$$

$d$ es la distancia al beat anterior y $T$ el periodo de la canción. El logaritmo castiga igual ir al doble que ir a la mitad. Después, un modelo oculto de Markov decide cuál beat es el "uno", y cada beat se lleva al golpe real de su batería.

En la mezcla se buscan los beats de A y los de B por separado, y se mide cuánto se alejan:

$$\text{separación} = P_{90}\left(\min_j \left|t^A_i - t^B_j\right|\right)$$

Aquí da 7 ms: 9 de cada 10 beats de A tienen uno de B a 7 ms o menos. Con más de 20 ms, la unión se rechaza.

### El tempo cambia de a poco

![El tempo de A y de B, beat a beat, durante el puente](docs/union_tempo.png)

El tempo avanza en escala logarítmica, para que cada beat cambie en la misma proporción:

$$\text{BPM}(n) = \text{BPM}_A\left(\frac{\text{BPM}_B}{\text{BPM}_A}\right)^{a(n)},\qquad 0 \le a(n) \le 1$$

$a(n)$ es la parte del cambio ya hecha en el beat $n$. Los puntos son los beats que midió el programa en la mezcla, de 4 en 4 para quitar el temblor del detector. Signalsmith Stretch cambia la velocidad sin cambiar el tono, y ninguna canción se estira más de 8 % mientras se oye.

### Cómo califica cada unión

Cada canción se parte en fragmentos de 8 beats. Si A tiene 150 y B tiene 150, hay 22 500 uniones posibles, y todas se califican a la vez con matrices. Dos de los factores:

$$\text{ritmo} = 0{,}6\,\cos(\mathbf r_A, \mathbf r_B) + 0{,}4\,e^{-(\Delta/0{,}05)^2}$$

$$\text{armonía} = 0{,}6\,\cos(\mathbf c_A, \mathbf c_B) + 0{,}4\,q$$

$\mathbf r$ es el dibujo de golpes en cada cuarto de beat, $\Delta$ la diferencia de tempo, $\mathbf c$ las 12 notas por beat (transformada Q constante) y $q$ la cercanía en el círculo de quintas. El volumen se mide en LUFS, con la norma ITU-R BS.1770:

$$\text{LUFS} = -0{,}691 + 10\log_{10}\bar z$$

$\bar z$ es la energía media del sonido filtrado como lo oye el oído, sin contar lo que está por debajo de −70 LUFS ni lo que queda 10 LU bajo el promedio.

La nota final es un promedio con pesos, que están en `config.yaml`:

$$S = \frac{\sum_k w_k f_k}{\sum_k w_k}$$

Los que más pesan son el gusto (0,4), el parecido con los DJs (0,4), el hit (0,35) y el ambiente (0,3). Las mejores uniones se arman de verdad y se vuelven a escuchar. Se rechaza la que tenga beats separados, dos voces o dos bajos a la vez, saltos de volumen, huecos, saturación o una frase cantada cortada a medias. Entre las que pasan hay un sorteo con ventaja para la mejor:

$$P(i) = \frac{e^{S_i/0{,}05}}{\sum_j e^{S_j/0{,}05}}$$

Con 0,05 puntos menos, una unión sale 2,7 veces menos.

### Cómo aprende de los votos

Para cada técnica estima la probabilidad de un voto bueno. Suma 6 votos imaginarios al promedio $m$, para que dos votos no manden:

$$g_t = \frac{b_t + 6m}{n_t + 6}$$

$b_t$ son los votos buenos de la técnica y $n_t$ todos sus votos. Una técnica nueva recibe además un impulso, $c_t = \max(0,\ 1 - n_t/10)$, que se acaba a los 10 votos.

Los efectos de cada receta se eligen con muestreo de Thompson. Cada opción saca un número de una distribución Beta con sus votos, y gana el mayor:

$$\theta_o \sim \text{Beta}(2 + \text{buenas}_o,\ 2 + \text{malas}_o)$$

Así prueba más lo que gusta, sin dejar de probar lo demás.

También hay un modelo del gusto: una regresión logística con 30 entradas (los factores, la técnica y lo medido en el audio).

$$p(\text{buena} \mid \mathbf x) = \frac{1}{1 + e^{-(\mathbf w^\top \mathbf x + b)}}$$

Se entrena con el método de Newton y un freno que acerca los pesos a cero ($\lambda = 40$):

$$\min_{\mathbf w, b}\ -\sum_i \left[y_i \ln p_i + (1 - y_i)\ln(1 - p_i)\right] + \frac{\lambda}{2}\lVert \mathbf w \rVert^2$$

Se examina solo: predice cada sesión con los votos anteriores. Hoy acierta el 57 % y el promedio por técnica el 59 %, así que todavía no influye. Empieza a pesar cuando le gane a ese promedio.

De las mezclas de DJs aprende sin votos. Cada compás de un cambio se explica como una suma de las dos canciones, $\text{sonido} \approx x\,A + y\,B$ con $x, y \ge 0$, y de cada cambio salen 24 medidas. Una mezcla del programa se compara con ellas:

$$\text{rareza} = \frac{1}{K}\sum_{k=1}^{K} \frac{|m_k - \text{mediana}_k|}{\text{RIC}_k}$$

RIC es el rango intercuartil. La nota de oficio es la parte de los cambios de DJ que son más raros que la mezcla: si 80 de cada 100 lo son, la nota es 0,80.

### Cómo sé si algo ayuda

Uso el área bajo la curva (AUC): la probabilidad de que una mezcla votada buena tenga más nota que una votada mala. Sale de la U de Mann-Whitney:

$$\text{AUC} = \frac{U}{n_{\text{buenas}}\; n_{\text{malas}}}$$

0,50 es adivinar y 1,00 es acertar siempre. Con los votos hasta el 26 de diciembre de 2026:

| Medida | Votos | AUC |
|---|---|---|
| Salto de tempo | 224 | 0,40: con más salto, peor |
| Ancla, dónde entra B | 46 | 0,66 |
| Parecido con los DJs | 162 | 0,58 |
| Batería con que llega B | 224 | 0,50: no ayuda |

En [COMO_FUNCIONA.md](COMO_FUNCIONA.md) está todo con más detalle.

## Instalar en Windows

Necesitas Windows 10 u 11 (solo lo probé en 11), [uv](https://docs.astral.sh/uv/) y FFmpeg, que se instala con `winget install Gyan.FFmpeg.Shared`.
Con una tarjeta NVIDIA analiza más rápido, pero también funciona sin ella.

```powershell
git clone https://github.com/R0otDrigo/dj-auto.git
cd dj-auto
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"
uv sync
.venv\Scripts\dj-auto.exe app
```

La primera vez descarga los modelos de su fuente oficial. La música la pones tú: agrégala desde la ventana o cópiala en `musica/`, con una carpeta por género.
Los demás comandos están en [CLAUDE.md](CLAUDE.md).

Si prefieres un instalador de doble clic, lo arma `.venv\Scripts\python.exe herramientas\empacar.py`. Para eso hace falta Inno Setup 6.

## Con qué viene entrenado

Trae lo aprendido de 209 mezclas que califiqué una por una hasta el 26 de diciembre de 2026. Son notas y medidas, sin audio, sin nombres de canciones y sin comentarios. Tus votos se suman a esos y se quedan en tu PC.
Lo que aprende de las mezclas de DJs no viaja: cada PC lo aprende de las mezclas que le des.
Si prefieres empezar de cero, pon `votos_de_base: false` en `config.yaml` antes de abrirlo por primera vez.

## Cómo va

Funciona, pero sigue en entrenamiento. Esto es lo medido hasta el 26 de diciembre de 2026:

- En los entrenamientos del 25 y del 26 de diciembre me gustaron 18 de 38 mezclas. Con la regla que no deja cortar una frase cantada, 15 de 26. En la primera sesión en vivo, 3 de 11. La meta es llegar a 8 de cada 10 en 50 votos seguidos.
- Los saltos grandes de tempo casi nunca gustan: con más de 14,5 % de diferencia, 3 de 20. En la fiesta el programa los evita con canciones puente.
- El modelo que intenta adivinar si una mezcla va a gustar acierta el 57 %, y el promedio por técnica el 59 %. Por ahora manda el promedio.
- También compara cada mezcla con 134 cambios hechos por DJs. En 162 votos, eso separa las buenas de las malas apenas mejor que el azar (0,58).
- La sesión más larga duró 72 minutos, sin parlantes conectados.
- Los valses todavía no los mezcla bien.
- Pasan las 356 pruebas automáticas.

En [ESTADO.md](ESTADO.md) está el detalle, también de lo que salió mal, y en [DECISIONES.md](DECISIONES.md) la razón de cada decisión.

## Licencia

DJ AUTO tiene la licencia [PolyForm Noncommercial 1.0.0](LICENSE.md). Puedes usarlo, estudiarlo, cambiarlo y compartirlo sin fines comerciales.
Para venderlo o usarlo en un negocio necesitas mi permiso.

Los modelos y programas de terceros tienen sus propias licencias, anotadas en [LICENCIAS.md](LICENCIAS.md). La música es de sus dueños.

Lo hice con ayuda de Claude Code.

## In English

DJ AUTO is a Windows app that mixes your own music like a DJ, entirely on your PC. It splits each song into drums, bass, melody and vocals, builds a bridge where both songs
play over a shared rhythm, measures the result before playing it and learns from your votes. The source is available for noncommercial use.
