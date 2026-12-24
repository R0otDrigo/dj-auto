# Estado

**Fase actual:** 1, motor básico. **El usuario decidió dejar la interfaz para el final y hacer antes el DJ que mezcla solo un género. Ya hay una primera versión; falta que la escuche.**
La fase 0 pasó con 30 de 30 (`evaluacion/fase0_votos.json`) y la revisó `revisor`.

## Funciona

- Capas con Demucs y huella por fragmento de 8 beats. Listas las 18 canciones de reggaetón y cumbia.
- Matriz de compatibilidad, 5 técnicas, reglas duras medidas sobre el audio, puntaje y sorteo con semilla.
- `dj-auto mezclar A B` entrega 5 WAV y `reporte.json`. `dj-auto escuchar` abre la página de opinión y de prueba a ciegas.
- 79 pruebas automáticas pasan. Una rompe mezclas a propósito y comprueba que cada regla lo detecta.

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

## Tercera tanda: momento hit y cortes suaves

- `huella/ganchos.py` estima el momento hit con repetición de la voz, fuerza, subida y canto. No está comprobado con tiempos marcados a mano.
- Indicio con 38 votos: B entraba en su hit o hasta 8 compases antes en 12 mezclas, 10 buenas. En las otras 26, 13 buenas.
- A ya no se corta en seco, los graves de B se igualan y se puede salir aunque la frase siguiente apenas haya arrancado.

| Pareja | Rechazadas de 15 | Mezclas |
| --- | --- | --- |
| TQG → Hawái (nueva) | 10 | 5 |
| 17 Años → Nunca Es Suficiente (nueva) | 12 | 3 |
| Wake Me Up → Titanium (nueva) | 1 | 5 |
| Vivir Mi Vida → La Vida Es Un Carnaval | 5 | 5 |
| La Bilirrubina → El Tiburón | 2 | 5 |
| Obsesión → Darte un Beso | 4 | 5 |

Votos de la tercera tanda: 14 buenas y 13 malas. No mejoró. El momento hit no predijo los votos.
Con 65 votos casi ninguna medida los predice; lo más claro es la técnica (eco 7 de 9, loop 10 de 14, voz sobre ritmo 7 de 17).

## Coros y transiciones inventadas (2026-12-23)

- Votos de las primeras tres sesiones: 4 buenas de 13. Queja más repetida: no respeta el momento hit.
- SongFormer marca los coros de las 36 canciones (2 a 8 s cada una, máximo 5,7 GB de video). Reemplaza las secciones y hits estimados.
- A no sale en pleno coro salvo que no exista otra mezcla válida. Pasa todavía en Danza Kuduro → Pepas.
- Técnica `inventada`: una búsqueda evolutiva arma una receta de capas por compás para cada pareja. Falta que el usuario la vote.
- Con 79 votos los coros nuevos predicen algo mejor que los hits viejos (0,58 contra 0,54; azar 0,50), sin certeza. No alcanza para entrenar.
- Un pedido que no se puede mezclar queda pendiente y se reintenta con la canción siguiente.
- El estirado de tempo usa varios procesos: 4,97 s a 0,54 s en la prueba.
- One More Time se mide unos 30 ms corrida contra todo y casi nada pasa la regla de 20 ms: esa sesión tardó 400 s.

La PC se colgó el 2026-12-23 al correr SongFormer sin tope de memoria. Todo trabajo pesado va con `herramientas/vigilar.py`.

## Hoy (2026-12-24)

- 92 votos, 51 buenos. Inventada 6 de 6; el resto de las sesiones `__v2`, 3 de 7.
- Las canciones suenan más: ritmos `tranquilo`, `normal` y `rapido` en `config.yaml`, con olas de energía y tres tipos de entrada.
- `dj-auto vivo`: ensayo de 5,5 min en tiempo real sin parlantes, sin huecos en las mezclas. Pedidos: 45 s y 129 s. **Falta probarlo con sonido real.**
- `motor/aprender.py` se rehace con cada voto (0,03 s). Examen con 69 votos no vistos: 62 % contra 55 % del promedio por técnica. Ventaja pequeña y aún incierta.
- Límite: aprende a elegir y combinar; no programa técnicas nuevas.
- Danza Kuduro no encuentra pareja en reggaetón (va a otro tempo): el programa busca en otros géneros.
- Lo que endurece la revisión de `revisor` está en `DECISIONES.md`.

## DJ continuo (`dj-auto dj`)

- Recibe un género o canción, elige las siguientes por compatibilidad, mezcla sin parar y atiende pedidos de género o canción.
- Da más oportunidad a las técnicas que el usuario vota buenas (`motor/gusto.py`).
- Tres sesiones de unos 8 minutos: Reggaetón → Salsa, Cumbia → Gasolina, Electrónica → Merengue. Tardaron de 80 a 230 s en `potente`.
- Los pedidos entraron entre 36 y 67 s después; la meta de 45 s no siempre se cumple.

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
  donde los golpes de batería quedaban de 0 a 6 ms. Rechaza de más: en electrónica rechazó 6 de 10 con golpes a 12 ms o menos. Desde el 2026-12-24 se mide con golpes de batería, con el mismo límite de 20 ms.
- Repetir la medida del perfil `basico` con el anticipo de B.
- Mezclas de VirtualDJ para la prueba a ciegas (pasa con 60 de 100) y fijar las 20 parejas de prueba.
- El 30 de 30 de la fase 0 es sobre canciones con las que también se diseñó el decodificador: falta probar con nuevas.
- Las secciones (coro, verso...) son una estimación sin comprobar.
- La medición de "dos voces juntas" usa las capas de cada canción, no una separación de la mezcla final.
- Decidir qué hacer con la licencia de los pesos de Demucs antes de vender.

## Pedido del usuario para más adelante

- **Debe funcionar con cualquier música, no solo con las canciones de prueba, y entrenarse con estilos variados.**
  Probar cada cambio con varias parejas y géneros, y comprobar con canciones que no se usaron para diseñar. El usuario pone las canciones.
- Interfaz: programa de Windows con ventana propia, local, con votos mientras suena. No rocola ni página web.
- Después de las 36 canciones, probar con 500. Analizar en una PC potente y copiar el resultado a otra.
- Motor: análisis matemático avanzado, no trucos simples.

## Votos de las sesiones `__v3` (2026-12-24)

**6 buenas de 17. Bajó frente a las `__v2` (9 de 13).** Son pocas para saber cuánto es suerte, pero los comentarios se repiten.
Total: 109 votos, 57 buenos. Inventada 9 de 13, loop 15 de 27, voz sobre ritmo 8 de 21.
Examen del modelo: 57 % contra 52 % del promedio por técnica (antes 62 % contra 55 %). La ventaja sigue sin confirmarse.

Lo que dijo el usuario, por tema:

- **Cortes bruscos de A** (Titanium → Wake Me Up, El Tiburón → Abusadora, La Rebelión → La Vida Es Un Carnaval; esta última además corta la voz y malogra el hit).
- **Suena opaco**: pasa en muchas mezclas, y pide no hacerlo. Revisar filtros (`barrido`) y graves/agudos que se quitan en los puentes y loops.
- **Transición vacía**: que siga sonando una voz mientras cambia (Hawái → Dile); hueco largo en el eco de El Cantante → La Rebelión.
- **Los loops no quedan** en muchas parejas. Los ve útiles solo para mantener la base; prefiere usar instrumentos de A para llegar al ritmo de B.
- **Se pierde el ambiente** entre canciones (Noche de Sexo → Hawái): continuar el movimiento que se está bailando.
- **Preparar el hit de B**, no soltarlo de frente. En Gasolina → Noche de Sexo se corta una palabra de B.

## Siguiente paso

1. Medir cada queja sobre esos audios antes de cambiar nada: brillo (agudos) durante el puente, voz cortada, vacío y caída de A.
2. Corregir: salida gradual de A, sin opacar, sin vacíos y con subida antes del hit de B. Loop solo como base.
3. Medir la continuidad de ambiente (ritmo, densidad, energía) entre canciones y usarla al elegir.
4. Después, piezas nuevas para `inventada` (eco, repeticiones, frenos).
5. Probar `dj-auto vivo` con parlantes.
6. Interfaz: programa de Windows que use el modo en vivo.
7. Ruta de las próximas 5 a 10 canciones, pensando en 500. Medir en una PC sin tarjeta de video y una fiesta larga.
8. Fijar las 20 parejas de prueba y comparar a ciegas con VirtualDJ.
