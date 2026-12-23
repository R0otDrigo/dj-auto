# Estado

**Fase actual:** 0, preparación y análisis. **En PARA: el usuario debe escuchar los clics.**

## Funciona

- 36 canciones analizadas sin errores, con WAV de clics en `salidas/clics/`.
- Prueba de 30, fijada antes de ver resultados: reggaetón 10, cumbia 8, salsa 8, merengue 4. Las otras 6 son extra.
- Decodificación de toda la canción (`analisis/decodificar.py`): evita clics dobles y el "uno" cada dos beats.
- Página de revisión con voto, correcciones y deshacer. 22 pruebas automáticas pasan.

## Medido con música real

- `potente`: de 1,4 a 4,3 s por canción. `basico` aproximado (4 núcleos, sin GPU): de 12 a 22 s en 5 canciones.
- Solo incluye beats, y falta medir en una i5 o i7 real.
- La confianza mide cuánto coinciden el modelo y la decodificación. No está comprobada de oído.

## Por escuchar con más cuidado

- Primer tiempo menos seguro: Llorarás (0,53), El Cantante, Pedro Navaja, Noche de Sexo, Ya Se Ha Muerto Mi Abuelo,
  Elsa, Vivir Mi Vida.
- Idilio salió a 188 BPM; las demás salsas, cerca de 100. Es el doble de velocidad.

## Falta

- El veredicto del usuario: pasa con 27 de 30.
- Frases, secciones, capas, voz, tono y energía: con la huella, en la fase 1.
- Decidir qué hacer con la licencia de los pesos de Demucs antes de vender.
- `revisor` debe revisar la fase 0 antes de cerrarla.

## Pedido del usuario para más adelante

- Fase 3: pantalla llamativa tipo rocola, con las canciones a la vista. Usar la skill de diseño.
- Motor: análisis matemático avanzado, no trucos simples.

## Siguiente paso

`dj-auto revisar`, votar las 30 y leer el resultado con `dj-auto estado`.
