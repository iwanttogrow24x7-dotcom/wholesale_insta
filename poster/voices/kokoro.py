"""Hindi voice made on this computer with Kokoro-82M. Free, needs no account, and its licence (Apache 2.0) allows use in ads."""
import hashlib
import json
import time
import unicodedata
import urllib.request
import wave
from pathlib import Path

from ..data import SetupError

CACHE = Path.home() / ".kokoro"
# A fixed version, so that the voice stays the same.
SOURCE = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231/"
SUMS = {"onnx/model.onnx": "8fbea51ea711f2af382e88c833d9e288c6dc82ce5e98421ea61c058ce21a34cb",
        "tokenizer.json": "77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34",
        "voices/hf_beta.bin": "cd83ae0bb9b2e4e4fb92b4973bd8d1822ca0036d3c498bf4fc89aa8e33917cc7"}  # hf_beta: female
RATE, LONGEST = 24000, 500


def fetch(name):
    """The file from the cache, or downloaded and checked."""
    f = CACHE / name
    good = lambda: f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() == SUMS[name]
    for pause in (0, 5, 20):
        if good():
            return f
        time.sleep(pause)
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(SOURCE + name, timeout=120) as r, open(f, "wb") as out:
                while part := r.read(1 << 20):
                    out.write(part)
        except OSError:
            continue
    if good():
        return f
    raise SetupError("The Hindi voice could not be downloaded.")


def sounds(texts):
    """How each text is spoken, in the signs that the voice knows."""
    import espeakng_loader
    from phonemizer import phonemize
    from phonemizer.backend.espeak.wrapper import EspeakWrapper
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
    spoken = phonemize([t.replace("।", ".") for t in texts], "hi", preserve_punctuation=True, with_stress=True, language_switch="remove-flags")
    # The voice says the rare sound of ख़ as ह, so the everyday ख is used.
    return [unicodedata.normalize("NFD", s).strip().replace("x", "kʰ") for s in spoken]


def make(texts, folder, cfg, secrets):
    """Speaks each text. Returns the sound files in the same order."""
    import numpy as np
    import onnxruntime
    vocab = json.loads(fetch("tokenizer.json").read_text("utf-8"))["model"]["vocab"]
    styles = np.fromfile(fetch("voices/hf_beta.bin"), np.float32).reshape(-1, 1, 256)
    model, files = onnxruntime.InferenceSession(str(fetch("onnx/model.onnx"))), []
    for n, signs in enumerate(sounds(texts)):
        ids = [vocab[c] for c in signs if c in vocab]
        if not 0 < len(ids) <= LONGEST:
            raise SetupError("The Hindi text is too long or empty.")
        sound = model.run(None, {"input_ids": np.array([[0, *ids, 0]]), "style": styles[len(ids)], "speed": np.ones(1, np.float32)})[0].squeeze()
        loud = np.flatnonzero(np.abs(sound) > 0.006)  # cuts the silence at both ends
        sound = sound[max(0, loud[0] - RATE // 20):loud[-1] + RATE // 10]
        files.append(folder / f"voice-{n}.wav")
        with wave.open(str(files[-1]), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
            w.writeframes((sound / max(1, np.abs(sound).max()) * 32000).astype("<i2").tobytes())
    return files
