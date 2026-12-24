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
