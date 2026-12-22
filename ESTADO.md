# Estado

**Fase actual:** 0, preparación y análisis. **Bloqueada: faltan canciones en `musica/`.**

## Funciona

- Entorno instalado; PyTorch calcula en la RTX 5070.
- Análisis de beats, primer tiempo, tempo por tramos y confianza, con y sin GPU.
- WAV con clics en `salidas/clics/` y página de revisión con voto, correcciones y deshacer.
- 18 pruebas automáticas pasan. Usan señales sintéticas, que son mucho más fáciles que la música real.

## Medido en señales sintéticas de 4 minutos

| Perfil | Tiempo | RAM pico |
| --- | --- | --- |
| `potente` | 2 a 4 s | 1,8 GB |
| `basico` aproximado (4 núcleos, sin GPU) | unos 7 s | 1,2 GB |

El perfil básico es una aproximación en un Core Ultra 9. Falta medir en una i5 o i7 real.
Solo incluye beats: separar capas costará mucho más.

## Falta

- Analizar 10 canciones reales, luego 30, y que el usuario escuche los clics. Pasa con 27 de 30.
- Comprobar que la confianza sirva con música real; aún no está calibrada.
- Frases, secciones, capas, voz, tono y energía: se harán con la huella en la fase 1.
- Decidir qué hacer con la licencia de los pesos de Demucs antes de vender.
- `revisor` debe revisar la fase 0 antes de cerrarla.

## Pedido del usuario para más adelante

- Fase 3: pantalla llamativa tipo rocola, con las canciones a la vista. Usar la skill de diseño.
- Motor: análisis matemático avanzado, no trucos simples.

## Siguiente paso

El usuario copia 30 canciones en `musica/`. Después: `dj-auto analizar --max 10`, revisar, y luego las 30.
