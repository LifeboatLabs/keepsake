"""Offline image search. No remote model loader or user-supplied model paths."""
from pathlib import Path
import functools
import json
import os
import re
import threading
import unicodedata

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT/"models"
LOCK = threading.Lock()
VERSION = "clip-b32-int8-v1"
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")


def installed():
    return all((MODELS/p).is_file() for p in ["tokenizer.json", "text_model_quantized.onnx", "vision_model_quantized.onnx"])


@functools.lru_cache(1)
def tokenizer():
    model = json.loads((MODELS/"tokenizer.json").read_text(encoding="utf-8"))["model"]
    ranks = {tuple(p.split(" ")): i for i, p in enumerate(model["merges"])}
    plain = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
    extra = iter(range(256, 512))
    alphabet = [chr(b) if b in plain else chr(next(extra)) for b in range(256)]
    return alphabet, ranks, model["vocab"]


def encode(text):
    alphabet, ranks, vocab = tokenizer()
    tokens = [49406]
    for word in re.findall(r"'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|[\W_]+",
                           unicodedata.normalize("NFC", text.lower()).strip()):
        word = word.strip()
        if not word:
            continue
        chars = [alphabet[b] for b in word.encode("utf-8")]
        chars[-1] += "</w>"
        while len(chars) > 1:
            rank, pos = min((ranks.get((v, chars[i+1]), 10**8), i) for i, v in enumerate(chars[:-1]))
            if rank == 10**8:
                break
            chars[pos:pos+2] = ["".join(chars[pos:pos+2])]
        tokens.extend(vocab[v] for v in chars)
    return tokens[:76] + [49407]


@functools.lru_cache(2)
def session(kind):
    import onnxruntime as ort
    ort.disable_telemetry_events()
    conf = ort.SessionOptions()
    conf.intra_op_num_threads = min(4, os.cpu_count() or 1)
    conf.inter_op_num_threads = 1
    return ort.InferenceSession(str(MODELS/(kind+"_model_quantized.onnx")),
                                sess_options=conf, providers=["CPUExecutionProvider"])


def embedding(kind, data):
    import numpy as np
    with LOCK:
        vector = session(kind).run(None, data)[0][0].astype("float32")
        return vector / max(1e-7, np.linalg.norm(vector))


def image_vector(path):
    import numpy as np
    with Image.open(path) as im:
        crop = ImageOps.fit(im.convert("RGB"), (224, 224), method=Image.Resampling.BICUBIC)
    pixels = np.asarray(crop, dtype=np.float32)/255
    pixels = (pixels - [0.48145466, 0.4578275, 0.40821073]) / [0.26862954, 0.26130258, 0.27577711]
    return embedding("vision", {"pixel_values": pixels.transpose(2, 0, 1)[None].astype(np.float32)})


def rank(text, vectors):
    import numpy as np
    query = embedding("text", {"input_ids": np.array([encode(text)], dtype=np.int64)})
    weights = [(float(np.dot(query, np.frombuffer(b, dtype="<f4"))), key)
               for key, b in vectors.items() if len(b) == 2048]
    return [key for _, key in sorted(weights, reverse=True)[:60]]


def load_index(root):
    index = {}
    path = root/".keepsake"/(VERSION+".bin")
    if path.is_file() and not path.is_symlink():
        with path.open("rb") as f:
            for _ in range(400000):
                record = f.read(2052)
                if len(record) < 2052:
                    break
                index[int.from_bytes(record[:4], "little")] = record[4:]
    return index


def index_path(root):
    return root/".keepsake"/(VERSION+".bin")
