"""Downloads the pretrained language model and turns texts into vectors, on this computer only."""

import hashlib
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ml" / "evaluation"))

import datasets  # noqa: E402

FOLDER = ROOT / "ml" / "models" / "multilingual-e5-small"
CACHE = ROOT / "ml" / "data" / "vectors.npz"
# MIT license. ONNX is data, not Python code, so loading it cannot run code as a pickle could.
COMMIT = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
SOURCE = f"https://huggingface.co/intfloat/multilingual-e5-small/resolve/{COMMIT}/onnx"
FILES = {
    "model.onnx": ("model_qint8_avx512_vnni.onnx",
                   "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
    "tokenizer.json": ("tokenizer.json",
                       "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
}  # fmt: skip
MAX_TOKENS = 256
SIZE = 384


def fetch() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, (remote, sha256) in FILES.items():
        path = FOLDER / name
        if not path.exists():
            print("downloading", name)
            path.write_bytes(datasets.download(f"{SOURCE}/{remote}"))
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
            raise SystemExit(f"{name}: the file does not match the recorded SHA-256")


def _compute(texts: Sequence[str], threads: int = 8) -> np.ndarray:
    fetch()
    tokenizer = Tokenizer.from_file(str(FOLDER / "tokenizer.json")).compile()
    ids = [e.ids for e in tokenizer.encode_batch([f"query: {t}" for t in texts])]
    ids = [i if len(i) <= MAX_TOKENS else [*i[: MAX_TOKENS - 1], i[-1]] for i in ids]
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    session = onnxruntime.InferenceSession(
        str(FOLDER / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    wanted = {i.name for i in session.get_inputs()}
    out = np.zeros((len(ids), SIZE), np.float32)
    order = sorted(range(len(ids)), key=lambda i: len(ids[i]))  # equal lengths need no padding
    for start in range(0, len(order), 32):
        part = order[start : start + 32]
        width = max(len(ids[i]) for i in part)
        tokens = np.ones((len(part), width), np.int64)
        mask = np.zeros((len(part), width), np.int64)
        for row, i in enumerate(part):
            tokens[row, : len(ids[i])] = ids[i]
            mask[row, : len(ids[i])] = 1
        feed = {"input_ids": tokens, "attention_mask": mask, "token_type_ids": tokens * 0}
        hidden = session.run(None, {k: v for k, v in feed.items() if k in wanted})[0]
        mean = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        out[part] = mean / np.linalg.norm(mean, axis=1, keepdims=True)
    return out


def vectors(texts: Sequence[str]) -> np.ndarray:
    """Keeps finished vectors, because computing thousands of them takes minutes."""
    keys = [hashlib.sha256(t.encode("utf-8", "replace")).hexdigest() for t in texts]
    known: dict[str, np.ndarray] = {}
    if CACHE.exists():
        with np.load(CACHE) as saved:
            known = dict(zip(saved["keys"].tolist(), saved["values"], strict=True))
    missing = {k: t for k, t in zip(keys, texts, strict=True) if k not in known}
    if missing:
        print("computing", len(missing), "vectors")
        known.update(zip(missing, _compute(list(missing.values())), strict=True))
        np.savez(CACHE, keys=np.array(list(known)), values=np.array(list(known.values())))
    return np.array([known[k] for k in keys])
