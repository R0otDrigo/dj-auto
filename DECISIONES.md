# Decisiones

| Fecha | Decisión | Motivo | Alternativa descartada |
| --- | --- | --- | --- |
| 2026-12-22 | Python 3.12 dentro de `.python/` | uv falló al instalar en AppData, que la app virtualiza | Python global |
| 2026-12-22 | PyTorch 2.9.1 con CUDA 13.0 | Hay versión de torchaudio del mismo número y reconoce la RTX 5070. Verificado con un cálculo real | PyTorch 2.16, sin torchaudio equivalente |
| 2026-12-22 | Beat This! `final0` en todos los perfiles | En señales sintéticas de 4 min tarda unos 7 s con 4 núcleos y sin GPU, y tiene menos sesgo que `small0` (de -4 a +1 ms contra +6 a +10 ms) | `small0` en el perfil básico |
| 2026-12-22 | Refinar cada beat entre cuadros | El modelo trabaja en pasos de 20 ms, igual al límite de la regla dura | Usar los tiempos sin ajustar |
| 2026-12-22 | No usar madmom | Solo hace falta para el modo DBN y complica la instalación | Modo DBN |
| 2026-12-22 | Correcciones separadas del análisis | Se pueden deshacer y sobreviven a un análisis nuevo | Sobrescribir los beats |
| 2026-12-22 | Una canción corregida cuenta como "mal" | La prueba de 27 de 30 mide el análisis automático | Contarla como correcta tras corregirla |
| 2026-12-22 | Demucs sin instalar por ahora | Se necesita desde la fase 1 y sus pesos no tienen licencia comercial clara | Instalarlo ya |
| 2026-12-22 | Decodificar beats y compases sobre toda la canción | El modelo solo marcaba "unos" cada 2 beats y duplicaba el pulso por tramos | Usar los picos del modelo tal cual |
| 2026-12-22 | La confianza pasa a ser el acuerdo (F1) entre modelo y decodificación | La anterior medía la regularidad, que la decodificación ya impone. Los valores no se comparan con los anteriores; el umbral 0,6 no cambió | Mantener la fórmula vieja |
| 2026-12-22 | Demucs `htdemucs` solo para desarrollo | La fase 1 necesita capas; la licencia de sus pesos sigue sin resolver | Esperar un modelo con licencia clara |
| 2026-12-22 | Lo que Demucs no asigna va a la capa de melodía | La suma de capas es idéntica al original y no hay cambio de sonido al unir | Alternar entre capas y original |
| 2026-12-22 | Estirar por tramos con error máximo de 5 ms por beat | Sirve para tempo en vivo y para que B vuelva a su tempo; con tempo fijo queda un solo tramo | Una sola velocidad para todo |
| 2026-12-22 | Renderizar por turnos de técnica | Si no, los renders se gastan en variantes de lo mismo | Solo las de mayor puntaje |
| 2026-12-22 | 15 renders en `potente` en vez de 10 | Con 5 técnicas da 3 intentos a cada una | 10, como sugería el plan |
| 2026-12-22 | Frases cantadas con umbral de 18 dB y silencio de 0,2 s | Con 26 dB y 0,3 s salían frases de 30 s | Los valores anteriores |
| 2026-12-22 | La voz de B releva a la de A antes del cambio, cuando A termina una frase | Lo pidió el usuario al escuchar la primera tanda | Solo asomar la melodía: medía unos 40 dB por debajo de A en varios casos y no se oía |
| 2026-12-22 | Salir y entrar solo cada 4 compases de una sección | Dos de las tres mezclas votadas malas entraban a mitad de frase | Dejarlo como un puntaje |
| 2026-12-22 | Correr la rejilla al golpe real de la batería | Una medida independiente bajó de 2-12 ms a 0-6 ms de desfase en 9 mezclas | Usar los beats del detector sin corregir |
| 2026-12-22 | Una sesión con opiniones no se pisa, se crea `__v2` | Las mezclas nuevas heredaban los votos de las viejas | Sobrescribir |
| 2026-12-23 | Si el anticipo abre a mitad de una frase de B, ese resto se calla | El usuario marcó la voz cortada; pasaba en varios loops | Descartar la mezcla |
| 2026-12-23 | Probar cada cambio en los 6 géneros | El usuario quiere que sirva para cualquier música; así salió el fallo de One More Time | Afinar solo con reggaetón |
| 2026-12-23 | Momento hit propio, sin modelo descargado | Lo pidió el usuario en 5 comentarios; usa datos que ya estaban en la huella | Modelo de secciones externo |
| 2026-12-23 | La percusión y la melodía de A se apagan bajo B en 8 beats | El usuario marcó cortes secos en salsa y merengue | Corte instantáneo |
| 2026-12-23 | Con golpes poco claros, el desfase se acerca al valor típico (-7 ms) | Corregir una sola canción de la pareja las separaba | Aceptar o descartar la medida |
| 2026-12-23 | Tope de 8 dB también para el loop | Salió un loop con un hueco de 22 dB; el loop de 8,5 dB fue votado malo | Dejarlo exento |
| 2026-12-23 | Primero el DJ continuo, después la interfaz | Lo decidió el usuario | Adelantar la pantalla |
| 2026-12-23 | El motor pondera las técnicas con los votos, con 6 votos de prudencia | Es lo único que los 65 votos distinguen | Entrenar ya un modelo: memorizaría |
| 2026-12-23 | Regla nueva: ningún hueco de más de 0,35 s en la transición | Salió uno de 0,75 s en Wake Me Up | Revisarlo a oído |
| 2026-12-23 | La página esconde lo ya calificado | El usuario no sabía si debía repetirlo | Mostrar todo |
| 2026-12-23 | SongFormer para coros, en un entorno aparte | Mis fórmulas ponían el hit a mitad de estrofa | All-In-One: menos preciso en su comparación y difícil en Windows |
| 2026-12-23 | Técnica que inventa recetas con búsqueda evolutiva | El usuario no quiere siempre los mismos efectos | DJtransGAN: solo volumen y ecualizador, sin capas |
| 2026-12-23 | Impulso de curiosidad a lo que tiene menos de 10 votos | Sin probar lo nuevo no se sabe si gusta | Elegir siempre lo ya votado |
| 2026-12-23 | Trabajo pesado con vigilante: 5 GB de RAM y 700 MB de video libres, 86 grados | La PC se colgó | Bajar solo el tamaño del modelo |
| 2026-12-23 | Separación medida con el golpe real de la batería, límite igual (20 ms) | El usuario lo dejó a mi criterio. En 7 parejas, un desajuste puesto a propósito de 30 ms se siguió detectando | Subir el límite |
| 2026-12-23 | Con más de 4 % de diferencia, A y B se acercan a un tempo intermedio (solo `inventada`) | Lo pidió el usuario en dos comentarios | Estirar solo B |
| 2026-12-23 | De ECC solo dos skills copiadas | Trae 329, casi todas ajenas al proyecto, y ganchos que corren solos en cada sesión | Instalar el plugin completo |
| 2026-12-23 | Graphify en su propia carpeta y solo para el código, sin sus ganchos | Trabaja local y sirve para ubicar funciones | `graphify claude install`, que se mete en cada búsqueda |
| 2026-12-24 | Coros pegados cuentan como un solo momento hit | SongFormer parte coros largos en 20 de 36 canciones y A salía en medio | Tratar cada trozo aparte |
| 2026-12-24 | Una corrección de ritmo de más de 8 ms necesita una segunda cuenta que la confirme | La medida usaba la misma cuenta que coloca los beats y podía aprobarse sola | Confiar en una sola |
| 2026-12-24 | Entradas por ola: inicio, antes del coro o hit, con duración propia | El usuario pidió no comerse las canciones: sonaban 107 s de mediana | Subir solo `maximo_s` |
| 2026-12-24 | Modelo del gusto propio con regresión logística, influencia según su examen con votos no vistos | El usuario quiere que aprenda solo al votar; con 92 votos una red memorizaría | Esperar a 300 votos |
| 2026-12-24 | Las recetas votadas buenas son padres de las nuevas | El usuario quiere que mejore lo que ya tiene y descubra más | Pesos al azar en cada pareja |
| 2026-12-24 | En vivo, una transición que llega tarde se guarda para la segunda pasada | En una PC lenta se descartaba y se buscaba de nuevo sin fin | Buscar otra vez |
| 2026-12-24 | Tres reglas nuevas: transición de 2 s o más, sin más de 2,5 s opaca ni 1,5 s vacía | Salen de medir los 109 audios votados: de 7 mezclas de menos de 2 s ninguna gustó | Dejarlo como un puntaje |
| 2026-12-24 | La base del coro de A se queda dando vueltas si la canción se apaga | Sin la voz de A quedaba solo el bombo y sonaba opaco | Subir los agudos con un filtro |
| 2026-12-24 | "Puente con eco" solo para tempos lejanos y con descuento en cambios normales | Se colaba entre canciones del mismo género | Usarlo como una técnica más |
| 2026-12-24 | La ruta de 6 canciones se rehace en cada cambio y con cada pedido | Con 500 canciones una lista fija no sirve en una fiesta; tarda milisegundos | Calcular el orden ideal de toda la biblioteca |
| 2026-12-24 | El vigilante espera turno y memoria, y guarda la misma parte de RAM en cualquier PC | Otro programa ocupó 19 GB y cortaba las pruebas a la mitad; con límites fijos, en 8 GB no arrancaba nunca | Límites fijos para 32 GB |
| 2026-12-24 | En los edits, el silencio propio del ritmo en el intro no cuenta como hueco | Con la base sola puede haber silencio entre golpes; falla si pasa de 0,35 s y además supera en 0,05 s al natural | Contarlo como hueco |
| 2026-12-24 | 20 parejas reservadas, elegidas por sorteo con semilla; sus votos no enseñan | Lo pide el plan para que la prueba a ciegas sea justa | Elegirlas a mano |
| 2026-12-24 | El instalador lleva solo Beat This!; Demucs y SongFormer se bajan aparte con aviso | Sus licencias no permiten repartirlos con seguridad | Incluirlos |
| 2026-12-24 | La interfaz será un programa de Windows con ventana propia | Lo decidió el usuario; reemplaza a la rocola y a la página web | Página web |
| 2026-12-24 | Propuesta sin decidir: publicar como código abierto con licencia tipo GPL cuando funcione en otra PC | SongFormer no permite vender y Demucs no lo deja claro | Vender ya |
| 2026-12-24 | "Misma palabra" exige que la palabra sea la última o penúltima de A y de las tres primeras de B, con las mismas reglas de frase y coro que el resto | Aflojarlas daría más uniones, pero cortando frases, que es de lo que el usuario se quejó | Aceptar palabras parecidas (quiero, quieres) |
| 2026-12-24 | "Mezclar ya" también adelanta un pedido que ya estaba listo | Solo avisaba que venía en camino, y la persona pidió que fuera ahora | Dejar el aviso |
| 2026-12-24 | Todo lo que se estira va a un proceso ayudante, aunque sea un tramo | La librería congelaba el motor hasta 2,9 s y con él la pausa y el volumen | Solo repartir cuando hay varios tramos |
| 2026-12-24 | Si el motor muere, el proceso del sonido sigue solo con la canción (vuelve atrás al llegar al final) y la ventana reabre el motor sin preguntar; si muere otra vez en 2 minutos, pregunta | Lo pide el plan: "si la IA falla, la música sigue". Antes la música paraba con el motor | Lista de respaldo aparte |
| 2026-12-24 | Una canción que no se puede medir se marca y se aparta; las demás siguen | Una sola dejaba sin mezclas a todo su género | Parar y avisar |
| 2026-12-24 | Los votos se guardan con confirmación de disco y al leer se salta lo ilegible, sin borrarlo | Un corte de luz a mitad de línea dejaba al DJ sin mezclar | Una base de datos |
| 2026-12-24 | Al agregar una carpeta, su nombre no cambia el género que la canción ya tenía; lo que la persona escribe, sí | Se perdían los géneros de una biblioteca importada | Preguntar canción por canción |
| 2026-12-24 | La prueba de las técnicas exige también la regla del salto de volumen; la voz sintética ahora es más baja que su música | La regla se ignoraba en las pruebas porque esa voz tapaba todo; el límite de 3 dB no cambió | Seguir ignorándola |
| 2026-12-24 | `bajos_juntos_beats: 0.5` es un margen puesto en la fase 1 que no se había anotado: el plan dice que los bajos no suenen juntos | En el cambio, la cola de un bajo y el inicio del otro se tocan un instante | Exigir 0 |
| 2026-12-24 | Se prepara 1 transición y se prevén 6 canciones, no 5 transiciones listas como dice el plan | Cada pedido o "Mezclar ya" las botaría, cada una cuesta de 25 a 30 s y ocupa memoria | Preparar 5 |
| 2026-12-24 | Si 6 intentos con 3 canciones quedan a más de 60 ms, se deja de buscar y esa canción se evita | Se perdían unos 8 minutos de cálculo | Seguir probando |
| 2026-12-24 | El modelo de ritmo se comprueba con SHA-256 desde `modelos.py`, sin tocar `beats.py` | Cambiar `beats.py` obligaría a analizar otra vez toda la biblioteca | Corregirlo ahí |
| 2026-12-24 | Se eliminan "corte en el uno" (8 buenas de 20) y "puente con eco" (0 de 2) | Lo pidió el usuario: no quiere que A se corte para que B suene de frente | Dejarlas con menos peso |
| 2026-12-24 | Fusión por pistas: un puente de 8 a 16 compases donde los instrumentos de A y B se relevan sobre una base que no para, y el tempo camina de A a B | Lo describió el usuario. De las 11 mezclas `__v4` solo gustaron 3, aunque todas cumplían las reglas: había que cambiar la forma de mezclar | Afinar las técnicas viejas; loops ajenos descargados |
| 2026-12-24 | Cada fusión inventa 600 planes y elige uno; la mitad son hijos de los planes votados buenos | El usuario quiere que innove sola. Límite: combina piezas programadas, no crea efectos nuevos | Plantillas fijas |
| 2026-12-24 | Los golpes desfasados se corrigen antes de descartar: se mueve B entera, o cada beat va a su golpe real. Se vuelve a medir con los mismos 20 ms | Lo pidió el usuario. Mover B exige que dos cuentas distintas digan lo mismo | Subir el límite |
| 2026-12-24 | "Relevo de bases" para tempos lejanos y como salida de emergencia: los ritmos no suenan juntos y las melodías se cruzan. En emergencia se avisa y su voto no enseña | Reemplaza al eco. "Llorarás" no dejaba salir porque su pulso se detecta a contratiempo | Quedarse pegado en la canción; un corte |
| 2026-12-24 | Los experimentos van en `entrenar`, no en la fiesta | Lo eligió el usuario | Una de cada cinco en la fiesta |
| 2026-12-24 | La duración del puente y si canta A encima de B lo deciden los votos | Lo eligió el usuario | Fijar 20 a 30 s |
| 2026-12-24 | Una mezcla guardada se repite igual y esas dos canciones van juntas más seguido | Lo eligió el usuario | Repetirla solo si coinciden; variarla a veces |
| 2026-12-24 | A sigue cantando hasta terminar una frase dentro del puente y B canta apenas A calla. Es una preferencia del plan, no una regla dura | Votos de las 5 primeras fusiones: 3 buenas de 5, con tres quejas de voz cortada o vacío largo. Había 16 a 25 s sin nadie cantando. En los 125 votos ese hueco solo no separa buenas de malas (0,44; azar 0,50), por eso no es una regla | Una regla de segundos sin voz |
| 2026-12-24 | La voz de A solo va sobre el bajo de B si sus notas se llevan (0,6 o más) | Es el mismo límite de "fusión con la voz de A" | Dejarla siempre |
| 2026-12-24 | Un plan pierde puntos si le pasa el ritmo a un tramo casi sin batería | Lo encontró una prueba al cambiar los votos | |
| 2026-12-24 | `entrenar --pareja A B` repite una pareja exacta; las reservadas no se pueden pedir | Sirve para comparar una queja antes y después | |
| 2026-12-24 | El programa aprende qué géneros combinan. Con 4 votos o más y casi ninguno bueno, evita juntarlos; un pedido manda igual | El usuario dijo en 3 malas que el problema era la pareja. Reggaetón con Salsa 0 de 7; Electrónica con Merengue 0 de 4 | Una lista fija de géneros escrita a mano |
| 2026-12-24 | Un voto malo entre géneros que no combinan no enseña nada sobre la técnica ni la receta | Castigaba a la fusión por algo que no era su culpa | Contarlo igual |
| 2026-12-24 | De una mezcla guardada se conserva el sonido, no la receta. Se usa aunque la otra canción sea de otro género, si su punto de salida no pasó y la canción no sonó hace poco | Así suena igual aunque cambien los votos o el programa. Ocupa de 5 a 15 MB | Volver a calcularla |
| 2026-12-24 | "Muy buena" cuenta doble, y Guardar aparece después de votar bien | Con más botones a la vez no cabían en la ventana chica con letra grande | Que Guardar también vote |
| 2026-12-24 | En la fiesta no hay recetas sin mirar lo aprendido ni impulso por técnica nueva (`inventar_en_fiesta`) | Es lo que eligió el usuario | |
| 2026-12-24 | Un plan gana puntos si la batería se releva al menos 2 compases antes del final del puente | Al usuario un cambio le quedó algo seco. Es una sola opinión: es una preferencia, no una regla | Una regla dura |
| 2026-12-24 | Los planes de fusión con relevo de bases también pueden durar 12 compases | Al usuario le pareció que A salía muy pronto | Fijarlos en 12 |
| 2026-12-24 | En la inventada, si no hay lugar para que B cante pronto, A sigue con sus frases siguientes en vez de callar | TQG → Hawái fue buena, pero con un rato largo sin voz: 11,5 s sin nadie cantando | Acortar el puente; una regla dura de segundos |
| 2026-12-24 | Callar la frase que A empezó justo antes del puente solo vale si A calla ahí de verdad | Ese silencio duraba hasta el final: en TQG se perdían cinco frases y quedaban 16 s sin nadie | |
| 2026-12-24 | Un pedido que no se puede mezclar pregunta con tres botones: poner antes una canción que sí combine, ponerla igual o seguir sin el pedido. Sin respuesta, lo intenta con la canción siguiente | Lo pidió el usuario: advertir y ofrecer opciones, sin parar la música | Decidir solo; parar y esperar |
| 2026-12-24 | "Ponerla igual" une por relevo de bases y su voto no enseña | La persona aceptó que podía sonar mal: no dice nada de la técnica | Contarlo como los demás |
| 2026-12-24 | La música nueva se prepara de a 5 por género, empezando por el que menos tiene listo. La persona puede elegir otro género a mitad de camino o preparar solo 10, 25 o 50 | Con 100 a 200 canciones pronto se puede tocar cualquier género sin esperar a que terminen todas | Por orden de carpeta; analizar todo antes |
| 2026-12-24 | Los coros se buscan cada 10 canciones nuevas y no al final de todas | Las primeras ya suenan con su coro bien puesto. Abrir SongFormer cuesta: por eso no va de a una | Al final; una por una |
| 2026-12-24 | Un archivo que no cambió de tamaño ni de fecha no se vuelve a leer (`biblioteca/archivos.json`) | "Buscar nuevas" leía completas todas las canciones, también las ya listas | Reconocerlas por el nombre |
| 2026-12-24 | Las cuatro pistas se escriben y se leen a la vez | Mismo archivo, byte por byte, y unas 3 veces más rápido | Otro formato, que ocupa más |
| 2026-12-24 | El programa aprende de mezclas de DJs que trae el usuario: reconoce sus canciones, mide cada cambio y usa esos planes como padres de fusiones nuevas | Lo pidió el usuario: votar de a una es lento y los DJs ya tienen experiencia. Todo en esta PC | Bajar mezclas de internet; entrenar un modelo grande, que necesita miles de horas |
| 2026-12-24 | De una mezcla ajena se guardan medidas, nunca audio | Es música de otros, y con las medidas basta | Guardar los trozos de cada cambio |
| 2026-12-24 | Los planes de DJs pesan menos que los votados, los cortes no enseñan y nada de eso cuenta como voto | Un DJ enseña cómo se hace; qué gusta lo dice el usuario, y pidió quitar los cortes | Contarlos como votos buenos |
| 2026-12-24 | Solo se miden los cambios donde las dos canciones están en la biblioteca | Para saber qué instrumento es de quién hace falta tener las dos por separado | Adivinar con la mezcla sola |
| 2026-12-24 | El largo de los puentes de DJs influye desde 20 cambios medidos | Con menos, una sola mezcla mandaría | Desde el primero |
| 2026-12-24 | Mientras B canta antes del cambio, las melodías bajan hasta 6 dB si su voz no queda 4 dB sobre lo demás. El ritmo no se toca | El usuario pidió que la voz de B se entienda mejor (Vivir Mi Vida → La Vida Es Un Carnaval) | Subir la voz, que puede saturar; bajar toda la canción A |
| 2026-12-24 | El código se publica con PolyForm Noncommercial 1.0.0 | El usuario quiere mostrarlo sin que lo vendan. Además SongFormer trae pesos no comerciales | GPL, que permite vender; CC BY-NC, que no está hecha para programas; sin licencia, que no deja ni usarlo |
| 2026-12-24 | Lo entrenado hasta hoy (140 mezclas) viene con el programa; los votos nuevos y todos los comentarios se quedan en la PC de cada uno | Lo pidió el usuario: que le sirva a quien lo baje, sin mostrar comentarios ni lo que se entrene después | Subir la carpeta de votos; entregar el programa sin entrenar |
| 2026-12-25 | Los cambios entre canciones desconocidas se encuentran porque lo nuevo no se parece a nada de lo que acaba de sonar, y se miden usando lo de antes y lo de después como muestra | Las mezclas del usuario casi no traen canciones de su biblioteca, y con el método anterior no enseñaban nada | Pedir todas las canciones; identificarlas por internet, que rompe la regla de todo local |
| 2026-12-25 | De esos cambios se guardan batería, bajo y melodía. La voz, el volumen y el largo exacto no | En los cambios de prueba con respuesta conocida, la voz falló por 2 a 3 compases y el largo salió unos 6 corto | Guardar todo y enseñar errores |
| 2026-12-25 | "No van juntas" es un botón aparte de Mala, y puede tocarse también después de una mala | Lo pidió el usuario. Un voto malo no dice si falló el efecto o la pareja: con 147 votos, cómo les fue antes a dos canciones no predice nada (0,51; azar 0,50) | Deducirlo de los votos; preguntar siempre el porqué |
| 2026-12-25 | Una pareja marcada no se junta sola en ningún orden. Si alguien la pide, se avisa y se puede poner igual. Como último recurso, antes que callar la música, también vale | Manda quien está en la fiesta, y el silencio es peor | Prohibirla siempre |
| 2026-12-25 | La mala de una pareja marcada no enseña sobre la técnica ni la receta, y cuenta en contra de esos dos géneros con el peso de un voto | Es lo mismo que ya se hacía con los géneros que no combinan | Que baste una pareja para desconfiar de los géneros |
| 2026-12-25 | No se castiga a canciones parecidas a las marcadas | Ninguna medida probada predijo qué pareja gusta. Se puede revisar cuando haya bastantes marcas | Un modelo entrenado con las marcas |
| 2026-12-25 | En una ventana angosta el cuadro del comentario aparece después de votar | Con el botón nuevo, la pregunta se quedaba sin lugar con letra grande | Botones más chicos; quitar la pregunta |
| 2026-12-25 | En la fiesta, el salto de tempo resta puntos, y más de 16 % solo si en toda la canción no hubo una salida hacia una cercana | De 150 votos, lo que más separó buenas de malas: 6 de 23 con más de 8 % de salto, 69 de 127 con menos | Prohibirlo: una canción sola en su tempo dejaría la fiesta pegada; cambiar de género sin que lo pidan |
| 2026-12-25 | Fundir los instrumentos suma 0,2 puntos frente a loops y saltos | Lo pidió el usuario varias veces, y en su fiesta fue 3 de 5 contra 0 de 6. En todos los votos la diferencia es chica, así que es más gusto que medida | Quitar el loop: con tempos lejanos casi no hay otra cosa |
| 2026-12-25 | Las notas que no se llevan no restan puntos aparte | Con y sin choque gustaron igual: 19 de 37 | Exigir tono compatible |
| 2026-12-25 | Pedir algo muy lejano en tempo avisa y ofrece una puente | Es el único caso sin una buena salida: mejor que lo sepa quien pide | Negarse; ponerla sin decir nada |
| 2026-12-25 | Un pedido de un género puede esperar hasta 112 s en vez de 45 si así entra una canción de tempo cercano | Entrar pronto con un salto de 30 % fue de lo que peor sonó | Entrar siempre dentro de 45 s |
