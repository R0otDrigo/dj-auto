"""Palabras con su tiempo, con Whisper. Usa el Python del programa y las librerías de modelos/whisper/libs.

Uso: python correr.py <modelos/whisper> <modelo> <trabajos.json> con [{"voz": ruta de voz.flac, "salida": ruta}, ...]
     python correr.py <modelos/whisper> <modelo> --bajar    baja los pesos de su fuente oficial y comprueba su SHA-256
Nunca escribe la letra en la consola: tiene derechos de autor.
"""

import json
import os
import sys
import time
from pathlib import Path

sitio, nombre, trabajos = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
sys.path.append(str(sitio / "libs"))   # al final: numpy y torch son los del programa

import numpy as np  # noqa: E402
import torch  # noqa: E402
import whisper  # noqa: E402

pesos = sitio / "pesos"
if trabajos == "--bajar":
    whisper._download(whisper._MODELS[nombre], str(pesos), False)
    sys.exit(print(f"{nombre}: pesos listos, SHA-256 correcto"))
if not (pesos / whisper._MODELS[nombre].split("/")[-1]).is_file():
    sys.exit(f"Faltan los pesos de {nombre}")   # aquí no se baja nada sin avisar

import soundfile as sf  # noqa: E402
import soxr  # noqa: E402

FS, VENTANA = 16000, 30
equipo = "cuda" if torch.cuda.is_available() else "cpu"
if equipo == "cuda":   # con tope: si no alcanza falla esa canción, no la PC
    libre, total = torch.cuda.mem_get_info()
    torch.cuda.set_per_process_memory_fraction(min(0.75, max(0.05, (libre - 1.2e9) / total)))
torch.set_num_threads(4)
modelo = whisper.load_model(nombre, equipo, str(pesos))   # vuelve a comprobar el SHA-256


def idioma(x: np.ndarray) -> str:
    """Se decide en los tres pasajes con más voz: el comienzo suele ser instrumental."""
    n = VENTANA * FS
    trozos = [x[i: i + n] for i in range(0, max(1, len(x) - n // 2), n)]
    suma: dict[str, float] = {}
    for t in sorted(trozos, key=lambda t: -float((t ** 2).mean()))[:3]:
        mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(t), modelo.dims.n_mels).to(equipo)
        for k, p in modelo.detect_language(mel)[1].items():
            suma[k] = suma.get(k, 0) + p
    return max(suma, key=suma.get)


for t in json.loads(Path(trabajos).read_text("utf-8")):
    t0 = time.time()
    try:
        x, fs = sf.read(t["voz"], dtype="float32", always_2d=True)
        x = soxr.resample(x.mean(1), fs, FS)
        x /= max(1e-6, float(np.abs(x).max()))
        lengua = idioma(x)
        r = modelo.transcribe(x, language=lengua, word_timestamps=True, beam_size=5, condition_on_previous_text=False,
                              hallucination_silence_threshold=2.0, fp16=equipo == "cuda", verbose=None)
    except (torch.cuda.OutOfMemoryError, OSError, RuntimeError) as e:
        print(f"SE SALTA una canción: {type(e).__name__}", flush=True)
        torch.cuda.empty_cache()
        continue
    palabras = [{"palabra": w["word"].strip(), "inicio": round(float(w["start"]), 2), "fin": round(float(w["end"]), 2),
                 "prob": round(float(w["probability"]), 3)} for s in r["segments"] for w in s.get("words", [])]
    parcial = Path(t["salida"] + ".tmp")
    parcial.write_text(json.dumps(palabras, ensure_ascii=False), "utf-8")
    os.replace(parcial, t["salida"])
    uso = torch.cuda.max_memory_allocated() / 1e9 if equipo == "cuda" else 0
    print(f"{time.time() - t0:.1f} s, {uso:.1f} GB de video, {lengua}, {len(palabras)} palabras", flush=True)
    time.sleep(0.5)
