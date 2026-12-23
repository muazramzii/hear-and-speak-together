"""One offline, isolated process per pinned model and device."""
import argparse
import hashlib
import io
import json
import os
import platform
import time
import wave
from importlib.metadata import version
from pathlib import Path

from synth import PROMPTS

HERE = Path(__file__).resolve().parent
REGISTRY = HERE.parents[1] / "docs/models/registry.json"
DECODE = dict(beam_size=5, temperature=0.0, vad_filter=True,
              condition_on_previous_text=False, task="transcribe")


def verify(path, info):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != info:
            raise ValueError(f"Checksum mismatch for {path.name}")


def valid(data):
    import struct
    try:
        if not 0 < len(data) <= 5 * 1024**2:
            return False
        with wave.open(io.BytesIO(data)) as w:
            n = w.getnframes()
            return (w.getparams()[:3] == (1, 2, 16000) and 0 < n <= 2621440
                    and len(w.readframes(n)) == 2 * n)
    except (EOFError, wave.Error, ValueError, OSError, RuntimeError, struct.error):
        return False


def wav(x):
    import numpy as np
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        w.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())
    return out.getvalue()


def samples(root):
    import numpy as np
    from faster_whisper.audio import decode_audio
    spec = json.loads((HERE / "public.json").read_text())
    for lang, texts in PROMPTS.items():
        public = [s for s in spec["samples"] if s["lang"] == lang]
        refs = json.loads((root / (lang + ".json")).read_text())
        assert refs["rev"] == spec["revision"]
        indexed = {r["name"]: r["ref"] for r in refs["rows"]}
        for i, s in enumerate(public):
            path = root / s["name"]
            verify(path, s["sha"])
            ref = indexed[s["name"]]
            if hashlib.sha256(ref.encode()).hexdigest() != s["text_sha256"]:
                raise ValueError("Reference changed")
            yield lang, "human", "clean", f"h{i}", ref, "", wav(decode_audio(str(path)) * 32768)
        for i, ref in enumerate(texts):
            x = decode_audio(str(root / f"{lang}{i}.wav")) * 32768
            wrong = texts[(i + 1) % 6] if i < 6 else ""
            yield lang, "synthetic", "clean", f"s{i}", ref, wrong, wav(x)
            if i in (2, 6):
                noise = np.random.default_rng(420 + i).normal(size=len(x))
                rms = np.sqrt(np.mean(x * x))
                for effect, arr in [
                    ("quiet", x * 0.03162278),
                    ("noise", x + noise * rms / 10**0.5),
                    ("clipped", x * (4 * 32768 / max(abs(x)))),
                ]:
                    yield lang, "synthetic", effect, f"s{i}", ref, wrong, wav(arr)
                for speed, label in [(0.8, "slow"), (1.25, "fast")]:
                    # Resampling changes pitch too. Report as a playback rate stressor.
                    arr = np.interp(np.arange(0, len(x), speed), np.arange(len(x)), x)
                    yield lang, "synthetic", label, f"s{i}", ref, wrong, wav(arr)
        for n in (1, 3, 6):
            yield lang, "control", "silence", str(n), "", "", wav(np.zeros(n * 16000))
        for key, data in [("empty", b""), ("garbage", bytes(2048)),
                          ("truncated", wav(np.ones(2000))[:-64])]:
            yield lang, "control", "invalid", key, "", "", data


def decode(model, lang, data):
    if not valid(data):
        return "invalid", ""
    segments, _ = model.transcribe(io.BytesIO(data), language=lang, **DECODE)
    text = " ".join(s.text.strip() for s in segments
                    if s.text.strip() and s.no_speech_prob < 0.6)
    return ("accepted" if text else "rejected"), text


def memory():
    if os.name == "nt":
        import ctypes as c
        class Mem(c.Structure):
            _fields_ = [("cb", c.c_uint32), ("faults", c.c_uint32)] + [
                (x, c.c_size_t) for x in "peak rss q1 q2 q3 q4 page peakpage private".split()]
        m = Mem()
        if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(m), c.sizeof(m)):
            raise OSError("Windows memory counters unavailable")
        return round(m.peak / 1048576, 2)
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss /
                 (1048576 if platform.system() == "Darwin" else 1024), 2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("name", choices=["base", "small"])
    p.add_argument("model", type=Path)
    p.add_argument("fixtures", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    args = p.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    import ctranslate2 as ct
    from faster_whisper import WhisperModel
    if args.device == "cuda" and (not ct.get_cuda_device_count() or
                                  "int8" not in ct.get_supported_compute_types("cuda")):
        raise SystemExit("CUDA INT8 unavailable")
    models = json.loads(REGISTRY.read_text())["models"]
    spec = next(s for s in models if s["repository"] == "Systran/faster-whisper-" + args.name)
    for name, item in spec["files"].items():
        verify(args.model / name, item["sha256"])
    inputs = list(samples(args.fixtures))
    result = dict(model=args.name, revision=spec["revision"], device=args.device,
                  bytes=sum(s["bytes"] for s in spec["files"].values()),
                  threads=4, decode=DECODE, versions={k: version(k) for k in
                  ["faster-whisper", "ctranslate2", "av", "numpy", "onnxruntime"]}, rows=[])
    start = time.perf_counter()
    model = WhisperModel(str(args.model), device=args.device, compute_type="int8",
                         cpu_threads=4, num_workers=1, local_files_only=True)
    result["load_s"] = round(time.perf_counter() - start, 4)
    result["compute"] = model.model.compute_type
    if not model.model.is_multilingual or not result["compute"].startswith("int8"):
        raise RuntimeError("Expected multilingual INT8")
    # Prime the runtime, including actual CUDA libraries, before measuring.
    prime = next(x for x in inputs if x[0] == "en" and x[3] == "s0")
    start = time.perf_counter()
    decode(model, "en", prime[-1])
    result["prime_s"] = round(time.perf_counter() - start, 4)
    for lang, source, kind, key, ref, wrong, data in inputs:
        start = time.perf_counter()
        try:
            status, text = decode(model, lang, data)
        except Exception as e:
            status, text = "failure", ""
            print(type(e).__name__, key, flush=True)
        latency = round(1000 * (time.perf_counter() - start), 3)
        result["rows"].append(dict(lang=lang, source=source, condition=kind,
            sample=key, ref=ref, hypothesis=text, wrong_target=wrong, status=status,
            ms=latency, sha256=hashlib.sha256(data).hexdigest()))
        print(args.name, lang, source, key, kind, status, latency, flush=True)
    result["peak_mib"] = memory()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{args.name}-{args.device}.json").write_text(json.dumps(result), encoding="utf8")
    if any(x["status"] == "failure" for x in result["rows"]):
        raise SystemExit("Inference errors recorded")


if __name__ == "__main__":
    main()
