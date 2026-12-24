"""Secciones de varias canciones con SongFormer. Corre en su propio entorno: lee una lista JSON y escribe otra.

Uso: python correr.py <repo del modelo> <trabajos.json> con [{"audio": ruta, "salida": ruta}, ...]
"""

import json
import os
import sys
import time
import types
from pathlib import Path

repo, trabajos = sys.argv[1], json.loads(Path(sys.argv[2]).read_text("utf-8"))
os.environ.update(SONGFORMER_LOCAL_DIR=repo, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
sys.path.insert(0, repo)
# msaf solo se usa al entrenar y arrastra dependencias viejas: se reemplaza por un hueco
msaf, evaluar = types.ModuleType("msaf"), types.ModuleType("msaf.eval")
evaluar.compute_results = None
msaf.eval = evaluar
sys.modules |= {"msaf": msaf, "msaf.eval": evaluar}

import librosa  # noqa: E402
import torch  # noqa: E402
from safetensors.torch import load_file  # noqa: E402

from configuration_songformer import SongFormerConfig  # noqa: E402
from modeling_songformer import SongFormerModel  # noqa: E402
from transformers import Wav2Vec2ConformerConfig  # noqa: E402

# Esa configuración se pedía por internet: se usa la copia guardada junto al modelo
_original = Wav2Vec2ConformerConfig.from_pretrained
Wav2Vec2ConformerConfig.from_pretrained = lambda *_, **__: _original(str(Path(repo) / "conformer_config.json"))

from transformers.models.wav2vec2_conformer import modeling_wav2vec2_conformer as conformer  # noqa: E402


def atencion(self, hidden_states, attention_mask=None, relative_position_embeddings=None, output_attentions=False):
    """La misma cuenta que la original con posiciones rotatorias, sin guardar la matriz entera en memoria."""
    b, n, _ = hidden_states.shape
    q = self._apply_rotary_embedding(hidden_states, relative_position_embeddings)
    partir = lambda y: y.view(b, n, self.num_heads, self.head_size).transpose(1, 2)
    y = torch.nn.functional.scaled_dot_product_attention(
        partir(self.linear_q(q)), partir(self.linear_k(q)), partir(self.linear_v(hidden_states)), attn_mask=attention_mask)
    return self.linear_out(y.transpose(1, 2).reshape(b, n, -1)), None


conformer.Wav2Vec2ConformerSelfAttention.forward = atencion

equipo = "cuda" if torch.cuda.is_available() else "cpu"
if equipo == "cuda":
    # Tope de memoria de video: si no alcanza, falla esa canción. Sin tope, Windows usa la RAM y la PC puede congelarse
    libre, total = torch.cuda.mem_get_info()
    torch.cuda.set_per_process_memory_fraction(min(0.75, max(0.05, (libre - 1.2e9) / total)))  # descuenta lo que ya usan otros
torch.set_num_threads(4)
modelo = SongFormerModel(SongFormerConfig.from_pretrained(repo))
pesos = {modelo._fix_state_dict_key_on_load(k)[0]: v for k, v in load_file(Path(repo) / "model.safetensors").items()}
faltan, sobran = modelo.load_state_dict(pesos, strict=False)
print("faltan", len(faltan), faltan[:5], "sobran", len(sobran), sobran[:5], flush=True)
if len(faltan) > 5:
    sys.exit("Los pesos no corresponden al modelo")
if equipo == "cuda":
    # Los pesos grandes se guardan ya en 16 bits: si no, quedan dos copias en la memoria de video
    for grande in (modelo.muq, modelo.musicfm):
        for pieza in grande.modules():
            if isinstance(pieza, conformer.Wav2Vec2ConformerEncoder):
                pieza.to(torch.bfloat16)
modelo.to(equipo).eval()
# La cabeza final es pequeña y trabaja en 32 bits; solo los dos modelos grandes usan precisión reducida
_infer = modelo.songformer.infer


def infer(input_embeddings, **k):
    with torch.autocast(equipo, enabled=False):
        return _infer(input_embeddings=input_embeddings.float(), **k)


modelo.songformer.infer = infer
for t in trabajos:
    if Path(t["salida"]).exists():
        continue
    t0 = time.time()
    x, _ = librosa.load(t["audio"], sr=24000)
    # Una canción larga entera no cabe en 8 GB: se analiza por partes de 5 minutos
    modelo.config.win_size = modelo.config.hop_size = 300 if len(x) > 330 * 24000 else 420
    try:
        with torch.autocast(equipo, torch.bfloat16, enabled=equipo == "cuda"):
            r = modelo(x)
    except torch.cuda.OutOfMemoryError:
        print("SIN MEMORIA, se salta", Path(t["audio"]).stem, flush=True)
        torch.cuda.empty_cache()
        continue
    parcial = Path(t["salida"] + ".tmp")
    parcial.write_text(json.dumps([{k: (round(float(v), 2) if k != "label" else v) for k, v in s.items()} for s in r]), "utf-8")
    os.replace(parcial, t["salida"])  # nunca queda un archivo a medias
    uso = torch.cuda.max_memory_allocated() / 1e9 if equipo == "cuda" else 0
    print(f"{time.time() - t0:.1f} s, {uso:.1f} GB", Path(t["audio"]).stem, flush=True)
    time.sleep(1)  # deja respirar a la pantalla y al equipo
