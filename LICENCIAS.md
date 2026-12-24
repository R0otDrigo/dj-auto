# Licencias

Revisado el 2026-12-22 en las páginas oficiales. Esto es un registro técnico, no una opinión legal.

| Pieza | Código | Pesos | Uso comercial |
| --- | --- | --- | --- |
| Beat This! | MIT | MIT, según su README | Permitido por la licencia. El README avisa que parte del material de entrenamiento tiene derechos de autor y que cada usuario debe evaluarlo |
| Demucs 4.1.0 (`adefossez/demucs`) | MIT | **Sin licencia clara.** El README dice que MusDB contiene datos solo para investigación | **Riesgo sin resolver.** Se usa solo en desarrollo hasta decidir |
| SongFormer | CC BY 4.0 | Incluye MuQ, **CC BY-NC 4.0**, y MusicFM, sin licencia clara de pesos | **No permitido para vender.** Solo desarrollo, igual que Demucs |
| PyTorch y torchaudio | BSD y otras permisivas | no aplica | Permitido |
| Signalsmith Stretch | MIT | no aplica | Permitido |
| python-stretch 0.3.1 (enlace de terceros) | MIT | no aplica | Permitido. Sin versiones nuevas desde febrero de 2025 |
| FFmpeg, paquete `Gyan.FFmpeg.Shared` 9.1 | GPL-3.0 en este paquete | no aplica | Vale para desarrollo. Para distribuir hay que cambiar a un paquete LGPL o cumplir la GPL |
| sounddevice 0.5.6 | MIT | no aplica | Permitido. Incluye PortAudio, de licencia tipo MIT |
| uv | Apache-2.0 o MIT | no aplica | Solo desarrollo |
| Git | GPL-2.0 | no aplica | Solo desarrollo |
| Graphify 0.9.133 (`graphifyy`), en `modelos/graphify/` | Apache-2.0 | no aplica | Solo desarrollo |
| Skills `mle-workflow` y `pytorch-patterns`, copiadas de ECC (affaan-m/ECC, © 2026 Affaan Mustafa) | MIT | no aplica | Solo desarrollo |

Leídas de los paquetes instalados: NumPy, SciPy, scikit-learn, psutil y soundfile (BSD), librosa (ISC),
PyYAML y einops (MIT), soxr (**LGPL-2.1 o posterior**: se puede vender, pero hay que cumplir sus condiciones al distribuir).

Pendientes de revisar antes de usarlas o distribuirlas: libsndfile (viene dentro de soundfile), librerías de CUDA
incluidas en PyTorch, Rubber Band, Whisper, ONNX Runtime y OpenVINO.
