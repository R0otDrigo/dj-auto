# Licencias

Revisado el 2026-12-22 en las páginas oficiales. Esto es un registro técnico, no una opinión legal.

El código propio va con PolyForm Noncommercial 1.0.0 (`LICENSE.md`): se puede usar y cambiar, no vender. Lo de la tabla conserva su propia licencia.

| Pieza | Código | Pesos | Uso comercial |
| --- | --- | --- | --- |
| Beat This! | MIT | MIT, según su README | Permitido por la licencia. El README avisa que parte del material de entrenamiento tiene derechos de autor y que cada usuario debe evaluarlo |
| Demucs 4.1.0 (`adefossez/demucs`) | MIT | **Sin licencia clara.** El README dice que MusDB contiene datos solo para investigación | **Riesgo sin resolver.** Se usa solo en desarrollo hasta decidir |
| SongFormer | CC BY 4.0 | Incluye MuQ, **CC BY-NC 4.0**, y MusicFM, sin licencia clara de pesos | **No permitido para vender.** Solo desarrollo, igual que Demucs |
| PyTorch y torchaudio | BSD y otras permisivas | no aplica | Permitido |
| Signalsmith Stretch | MIT | no aplica | Permitido |
| python-stretch 0.3.1 (enlace de terceros) | MIT | no aplica | Permitido. Sin versiones nuevas desde febrero de 2025 |
| FFmpeg, paquete `Gyan.FFmpeg.Shared` 9.1 | GPL-3.0 en este paquete | no aplica | Solo desarrollo. No va en el instalador |
| FFmpeg n9.1 estático de BtbN (win64-lgpl) | LGPL-3.0 | no aplica | Va en el instalador como programa aparte, con su licencia, su configuración y el enlace al código |
| libsndfile (dentro de soundfile) | LGPL-2.1 o posterior | no aplica | Permitido como biblioteca suelta y reemplazable, con su aviso |
| certifi y tqdm | MPL-2.0 (tqdm también MIT) | no aplica | Permitido con su aviso |
| lameenc (LGPL-3.0), sphn (Apache-2.0) y hf-xet | varias | no aplica | Se quitan del instalador: no hacen falta |
| Inno Setup 6.7.3 | Licencia propia, gratuita | no aplica | Solo para armar. Pide comprar licencia a usuarios comerciales con ingresos de más de 5.000 USD al año |
| sounddevice 0.5.6 | MIT | no aplica | Permitido. Incluye PortAudio, de licencia tipo MIT |
| PySide6-Essentials y shiboken6 6.12.1 | LGPL-3.0 (o GPL) | no aplica | Permitido si la librería queda aparte y se puede reemplazar, con su aviso de licencia |
| Whisper (`openai-whisper` 20250625, pesos `large-v3-turbo` y `small`), en `modelos/whisper/` | MIT | MIT, según su README | Permitido. Solo para "misma palabra". No va en el instalador. La letra transcrita tiene derechos de autor: se queda en la biblioteca del usuario |
| tiktoken, more-itertools (MIT) y regex (Apache-2.0 y CNRI-Python), con Whisper | varias | no aplica | Permitido |
| uv | Apache-2.0 o MIT | no aplica | Solo desarrollo |
| Git | GPL-2.0 | no aplica | Solo desarrollo |
| Graphify 0.9.133 (`graphifyy`), en `modelos/graphify/` | Apache-2.0 | no aplica | Solo desarrollo |
| DJustify (`ddman1101/DJustify`, © 2026 Wei-Han Hsu y los autores de DJustify) | MIT | no aplica | Permitido. Solo se tomaron su idea y sus números (cinco capas, 0,6 beat, 1,2 s, 1 s, 6 s) para `huella/anclas.py`; no se copió código |
| Skills `mle-workflow` y `pytorch-patterns`, copiadas de ECC (affaan-m/ECC, © 2026 Affaan Mustafa). Aviso en `.claude/skills/LICENSE-ECC.txt` | MIT | no aplica | Solo desarrollo |

Leídas de los paquetes instalados: NumPy, SciPy, scikit-learn, psutil y soundfile (BSD), librosa (ISC),
PyYAML y einops (MIT), soxr (**LGPL-2.1 o posterior**: se puede vender, pero hay que cumplir sus condiciones al distribuir).

El instalador solo incluye los pesos de Beat This!. Demucs y SongFormer se bajan de su fuente oficial, con aviso y verificación.

Pendientes de revisar antes de distribuir: bibliotecas de Microsoft (msvcp140, vcruntime140, vcomp140) y de Intel (libiomp5md)
que vienen dentro de los paquetes, y las de CUDA, que se bajan aparte.
