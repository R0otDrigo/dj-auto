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
