# DJ AUTO: instrucciones completas del proyecto

Eres el líder técnico de este proyecto. Vas a construir, por fases, un programa que mezcla música solo, con calidad de DJ. Lee todo este archivo antes de escribir código.

## 1. Meta

Un programa local para Windows que toma una carpeta de música y la mezcla como un buen DJ: a tiempo, con técnicas variadas y sin sonar monótono. Lo usará gente que nunca mezcló, en fiestas y locales que hoy contratan un DJ.

Tres modos:

- **Automático:** ordena y mezcla una lista o un género completo.
- **Siguiente:** la persona hace clic en una canción y esta entra en el próximo punto musical bueno.
- **Con base:** la persona elige un ritmo (dembow, cumbia, salsa) y varias canciones. El programa monta voces y melodías encima, con loops y efectos, como un edit de TikTok. Se puede exportar.

Géneros, en este orden: reggaetón, cumbia, salsa. Después merengue, bachata y electrónica.

Fuera de alcance por ahora: cámara, micrófonos, lectura del público, celular y nube.

## 2. La idea que nos diferencia

Un automix común une el final de A con el inicio de B. Nosotros comparamos **cada fragmento de A con cada fragmento de B** y buscamos dónde encajan mejor. El motor prueba muchas transiciones en secreto y toca solo una de las mejores.

## 3. Reglas de trabajo

1. Trabaja por fases. No empieces una sin haber pasado la prueba de la anterior.
2. Donde dice **PARA**, detente, dime qué audio debo escuchar y espera mi respuesta. Tú no puedes juzgar de oído; yo sí.
3. No digas que algo suena bien. Reporta lo medido y lo que falta escuchar.
4. No cambies una prueba ni un umbral para que un resultado pase. Si un umbral está mal, explícalo y pregúntame.
5. Nunca modifiques, muevas ni borres nada de `musica/`. No descargues canciones.
6. Todo corre local y sin API de pago. Internet solo para instalar librerías y modelos.
7. Haz commits locales pequeños. No subas nada a GitHub sin que yo lo pida. Excluye música, audios generados y modelos en `.gitignore`.
8. Antes de usar una librería o un modelo, revisa su licencia actual y anótala en `LICENCIAS.md`: código, pesos y uso comercial por separado.
9. Los números de este archivo son valores iniciales. Ponlos en `config.yaml`, no dispersos en el código.
10. Si algo falla dos veces por la misma causa, busca la causa raíz antes de probar otro parche.
11. Háblame en español simple. Documentación y comentarios en español.

Mantén estos archivos para poder retomar en otra sesión:

- `CLAUDE.md`: resumen corto, comandos y reglas. Menos de 150 líneas; el detalle queda aquí.
- `ESTADO.md`: fase actual, qué funciona, qué falla y el siguiente paso.
- `DECISIONES.md`: decisión, motivo y alternativa descartada.

## 4. Equipos donde debe funcionar

Desarrollamos en una PC potente, pero el producto final debe correr en una PC común.

| Perfil | Equipo | Cómo trabaja |
| --- | --- | --- |
| `potente` | RTX 5070, Core Ultra 9 | Modelos grandes, más candidatas y entrenamiento |
| `medio` | GPU modesta | Modelos medianos |
| `basico` | Intel i5 o i7 de 12.ª generación, gráficos integrados, 16 GB de RAM | Modelos ligeros en CPU o gráficos integrados, análisis en segundo plano |

Principios:

- **Entrenar en la potente, ejecutar en la básica.** El modelo propio debe ser pequeño y exportarse a ONNX.
- **Lo pesado se hace antes.** Separar y analizar ocurre una vez por canción, incluso la noche anterior. En la fiesta solo se toca audio ya preparado.
- **Biblioteca portátil.** Una PC potente analiza y exporta los datos; una básica los importa sin repetir el trabajo.
- **Mismo motor, distinta cantidad.** El perfil básico prueba menos candidatas. No cambian las reglas de calidad.
- **Detección automática** del perfil, con opción de cambiarlo a mano.
- CUDA nunca es obligatorio. Prueba ONNX Runtime en CPU y OpenVINO en gráficos Intel, y elige según mediciones.

Metas iniciales para `basico`:

| Medida | Meta |
| --- | --- |
| CPU al reproducir | menos de 15 % |
| RAM total en la fiesta | menos de 4 GB |
| Preparar una transición | menos de 30 s |
| Analizar una canción de 4 minutos | menos de 5 min |
| Cortes de audio en 4 horas | 0 |

Desde la fase 1, ejecuta también cada prueba sin GPU y con núcleos limitados. Eso es solo una aproximación: la meta se aprueba en una PC i5 o i7 real.

## 5. Arquitectura

```text
musica/ -> Separar -> Medir -> Ficha (SQLite + archivos)         una vez por canción
Ficha A + Ficha B -> Generar -> Descartar -> Renderizar -> Puntuar -> Mezcla lista
Pantalla -> cola y botones -> Reproductor -> parlantes            en vivo
Votos -> ajustan el puntaje
```

- Python para el análisis, el motor y el entrenamiento.
- El reproductor va en un proceso aparte. Solo une A, transición y B con precisión de muestra. Si la IA falla, la música sigue.
- La pantalla es una página web local.
- Si las mediciones muestran que hace falta, reescribe solo la pieza lenta en Rust o C++.

Carpetas:

```text
dj-auto/
  musica/              solo lectura
  biblioteca/          fichas y capas
  salidas/             transiciones y reportes
  src/dj_auto/         analisis, huella, tecnicas, motor, modelo, reproductor, app
  pruebas/             automáticas y parejas fijas
  evaluacion/          prueba a ciegas y votos
  modelos/
  .claude/agents/
  .claude/skills/
```

Herramientas de partida, por verificar antes de fijarlas:

- Beats y compases: Beat This!
- Voz, batería, bajo y melodía: Demucs, versión mantenida (`adefossez/demucs`)
- Tempo y tono: Signalsmith Stretch. Rubber Band es GPL o de pago; úsalo solo para comparar.
- Señal: NumPy, SciPy, librosa, soundfile, FFmpeg
- Letra con tiempos: Whisper local, solo para la técnica "misma palabra"
- Modelos: PyTorch con una versión de CUDA compatible con la RTX 5070, y ONNX Runtime

No uses All-In-One al inicio: complica la instalación en Windows. Detecta las secciones con código propio.

## 6. Análisis y huella

Por canción guarda:

- Beats, primer tiempo del compás y mapa de tempo variable
- Frases de 4, 8 y 16 compases
- Secciones: intro, verso, coro, puente, instrumental, final
- Voz, batería, bajo y melodía separados
- Zonas con voz principal, melodía cantada y silencios
- Tono y acordes por tramo
- Volumen y energía por tramo
- Confianza de 0 a 1 en cada dato

Si la confianza del beat es baja, permite solo cortes y efectos.

Para ahorrar disco, conserva las capas de los tramos útiles y borra las temporales que tú generaste.

Divide cada canción en fragmentos de 8 beats alineados al compás. La **huella** de cada fragmento contiene:

- **Ritmo:** BPM con su mitad y su doble, patrón de golpes por capa, microtiempo y parecido a dembow, clave, güiro o tumbao
- **Voz:** presencia, rango, contorno de la melodía, sílabas por beat y respiraciones
- **Armonía:** notas presentes, tono, acordes y transposición necesaria
- **Energía:** volumen, brillo, densidad y tendencia (sube, baja, estable)
- **Posición:** sección, lugar en la frase y distancia al coro

Con eso, calcula una matriz de compatibilidad entre todos los fragmentos de A y B. Debe ser rápida: es cálculo vectorizado, sin red neuronal en la primera versión.

## 7. Motor de mezcla

1. **Generar.** Toma las 16 mejores uniones de la matriz, en zonas distintas, y crúzalas con las técnicas disponibles.
2. **Descartar** lo que rompa una regla dura, sin renderizar.
3. **Renderizar** las 10 mejores en `potente`; menos en `basico`.
4. **Medir de nuevo** beats, voces, bajo y volumen sobre el audio final.
5. **Elegir** por sorteo ponderado entre las 3 mejores, con semilla registrada para repetir el resultado.

Reglas duras:

- Dos voces principales juntas más de 2 beats
- Dos bajos a la vez
- Beats de A y B separados más de 20 ms
- Tempo cambiado más de 8 % en una mezcla larga
- Transposición de una voz mayor de 2 semitonos
- Salto de volumen mayor de 3 dB que no sea intencional
- Salida en medio de una frase cantada
- Saturación o clics en el audio

Puntaje de 0 a 1 por factor:

```text
S = w1*ritmo + w2*armonia + w3*frase + w4*energia + w5*voz + w6*limpieza + w7*variedad
```

`variedad` baja si la técnica se usó en los últimos 5 cambios. Guarda el desglose para poder explicar cada elección.

En vivo, prepara las próximas 5 transiciones. Para cambios de último momento ten siempre un corte simple listo. Tras la mezcla, B vuelve poco a poco a su tempo original.

### Técnicas

| Técnica | Qué hace | Fase |
| --- | --- | --- |
| Corte en el uno | A termina y B entra en el primer tiempo | 1 |
| Cambio de bajo | Suenan juntas y el bajo pasa de A a B | 1 |
| Eco y salida | La última palabra de A se repite y entra B | 1 |
| Loop que se acorta | Un tramo se repite cada vez más corto y cae B | 1 |
| Voz sobre ritmo | La voz de A sigue sobre el ritmo de B | 1 |
| Capas | Batería, bajo, melodía y voz cambian por turnos | 2 |
| Adelanto del coro | Se oye un pedazo de B antes de entrar | 2 |
| Filtro | A se apaga gradualmente | 2 |
| Freno o giro atrás | A se detiene como un disco; uso poco frecuente | 2 |
| Puente de percusión | Solo percusión une A y B | 2 |
| Rampa de tempo | Acelera o frena en 8 o 16 compases | 2 |
| Misma palabra | A y B se unen en una palabra que comparten | 2 |

Cada técnica es un módulo con la misma interfaz: requisitos, parámetros, render y pruebas. Agregar una nueva no debe obligar a tocar el motor.

### Reglas por género

| Género | BPM aprox. | Cuidar | Preferir |
| --- | --- | --- | --- |
| Reggaetón | 85-105 | Dembow y coro | Voz sobre ritmo, cambio de bajo, loop |
| Cumbia | 85-115 | Tempo variable en vivo | Capas, percusión |
| Salsa | 160-220 | Clave, metales y coros largos | Corte en frase, eco, percusión |
| Merengue | 120-160 | Energía constante | Corte en el uno, loop |
| Bachata | 115-135 | Guitarra y voz continuas | Filtro, eco |
| Electrónica | 120-130 | Mezclas largas y drops | Capas, filtro |

Compara siempre también la mitad y el doble del tempo: una salsa a 190 puede contarse a 95.

## 8. Nuestra propia IA

No entrenes un modelo gigante ni uno que genere música. Entrena dos modelos pequeños con datos de mi biblioteca, en mi PC. Las reglas duras siempre mandan sobre los modelos.

**Modelo 1: ¿estos fragmentos combinan?** Aprende sin que yo etiquete:

- Ejemplos buenos: capas de una misma canción, en su posición original.
- Ejemplos malos: las mismas capas desplazadas en el tiempo, transpuestas, con otro tempo o de otra canción.
- Evita malos falsos: un loop desplazado un compás puede sonar perfecto.
- Separa entrenamiento y prueba **por canción**, nunca por fragmento.
- Tamaño inicial: menos de 5 millones de parámetros. Exporta a ONNX y prueba una versión int8.

**Modelo 2: ¿cuál mezcla prefiere la gente?** Aprende de votos "A suena mejor que B":

- Empieza con un modelo simple sobre los factores del puntaje.
- Actívalo desde unos 300 votos.
- Nunca entrenes con las 20 parejas de prueba.

Compara cada modelo con el puntaje hecho a mano. Úsalo solo si mejora en datos que no vio y cumple las metas de `basico`. Si no mejora, dímelo y dejamos las reglas.

Con pocas canciones el modelo 1 va a memorizar. Antes de entrenarlo, calcula cuánta música hay y dime si alcanza.

## 9. Agentes

Crea estos subagentes en `.claude/agents/`, cada uno con una descripción clara y solo las herramientas que necesite:

| Agente | Responsable de |
| --- | --- |
| `analista-audio` | Beats, capas, secciones, tono y huella |
| `motor-mezcla` | Matriz, técnicas, reglas y render |
| `entrenador-ia` | Datos, modelos, comparaciones y ONNX |
| `rendimiento` | Perfiles de equipo, CPU, RAM y tiempos |
| `app-reproductor` | Reproductor, pantalla y botones |
| `revisor` | Solo lectura: revisa código, mediciones y trampas en pruebas |

Uso:

- Tú coordinas, defines las interfaces e integras.
- Usa agentes en paralelo solo con tareas independientes y archivos distintos.
- Las tareas pequeñas hazlas tú directamente, para no gastar uso de más.
- Al cerrar cada fase, `revisor` revisa el trabajo sin haber participado en él.

## 10. Skills

Crea estas skills en `.claude/skills/<nombre>/SKILL.md` cuando el procedimiento ya funcione, no antes. Apóyalas en scripts del proyecto:

| Skill | Qué hace |
| --- | --- |
| `analizar-biblioteca` | Analiza canciones nuevas y reporta las dudosas |
| `probar-mezcla` | Recibe dos canciones y entrega 5 transiciones con reporte |
| `nueva-tecnica` | Crea una técnica con su módulo y sus pruebas |
| `evaluar-a-ciegas` | Prepara la prueba, recoge votos y calcula resultados |
| `medir-rendimiento` | Compara los perfiles con las metas |
| `cerrar-fase` | Corre las pruebas, llama a `revisor` y actualiza `ESTADO.md` |

## 11. Fases

### Fase 0: preparación y análisis

- Revisa GPU, Python, FFmpeg, espacio en disco y las canciones disponibles.
- Crea el proyecto, los archivos de estado y los agentes.
- Verifica con un cálculo real que PyTorch usa la GPU.
- Analiza 10 canciones y luego 30.
- Genera por canción un WAV con un clic en cada beat y otro más agudo en el primer tiempo.
- Crea una forma simple de corregir a mano beats y primer tiempo.

**PARA.** Yo escucho los clics.
**Pasa si:** el beat y el primer tiempo son correctos en 27 de 30 canciones.

### Fase 1: motor básico

- Huella, matriz, 5 técnicas, reglas duras, puntaje y reporte. Reggaetón y cumbia, sin pantalla.
- Entrada: dos canciones. Salida: 5 WAV variados, con el motivo de cada elección.
- Página local de prueba a ciegas: orden al azar, mismo volumen, nombres ocultos, votos y segundo exacto del error.
- Mide también el perfil `basico`.

**PARA** con las primeras 5 mezclas, antes de ajustar nada más.
**Pasa si:** gana al menos 60 de 100 comparaciones a ciegas contra VirtualDJ.

### Fase 2: motor completo e IA propia

- Las 12 técnicas, salsa, cambios entre géneros y modo con base.
- Modelos 1 y 2, comparados con las reglas.
- Orden automático de una lista por energía, tono y tempo.

**PARA** con un set de 30 minutos y tres edits con base.
**Pasa si:** gana al menos 60 de 100 contra djay. Mide también contra un DJ humano y reporta la diferencia tal como salga.

### Fase 3: app

- Una pantalla: lo que suena, la cola y la biblioteca. Sin perillas ni BPM, salvo en modo avanzado.
- Botones: Mezclar ya, Energía, Base, Loop, Efecto, Buena, Mala. Todos entran en el siguiente beat o compás.
- Exportar mezclas, importar biblioteca analizada, lista de respaldo e instalador de Windows.

**PARA** para probarla con personas.
**Pasa si:** 5 personas que no son DJ la usan 2 horas sin ayuda y se cumplen las metas en una PC i5 o i7 real.

### Fase 4: piloto

- Prueba continua de 4 horas, registro de errores y recuperación automática.
- Tres reuniones y luego un local, conmigo presente.

**Pasa si:** hay 4 horas sin cortes y el local quiere repetir.

## 12. Pruebas

Automáticas en cada cambio:

- Señales sintéticas con beat, tono y volumen conocidos
- Error de beat, choque de voces y bajos, saturación, clics y saltos de volumen
- Unión exacta entre A, transición y B
- Mismo resultado con la misma semilla
- Funcionamiento sin GPU
- Archivos dañados, muy cortos, mono o con nombres con tildes

De oído:

- 20 parejas fijas: 10 fáciles y 10 difíciles, reservadas para evaluar
- Mínimo 10 oyentes con 10 comparaciones cada uno
- Yo entrego las mezclas de VirtualDJ, djay y del DJ humano. Si faltan, pídemelas; no las simules.

## 13. Empieza ahora

1. Resume en máximo 10 líneas lo que entendiste.
2. Revisa el equipo y la carpeta `musica/`.
3. Dime si algo de este plan no conviene, con tu alternativa.
4. Pregunta solo lo que realmente te bloquee.
5. Ejecuta la fase 0 hasta el primer **PARA**.
