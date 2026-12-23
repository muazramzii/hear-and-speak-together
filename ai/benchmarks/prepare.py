"""Opt-in public test inputs. Never read the app DB, request logs or media."""
import argparse
import hashlib
import json
import tarfile
from pathlib import Path

from run import HERE, REGISTRY, verify
from synth import synthesize


def public(root):
    import httpx
    spec = json.loads((HERE / "public.json").read_text())
    root.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for lang, config in [("en", "en_us"), ("ms", "ms_my")]:
            base = ("https://huggingface.co/datasets/google/fleurs/resolve/"
                    + spec["revision"] + "/data/" + config + "/")
            meta = client.get(base + "test.tsv").raise_for_status()
            refs = {x.split("\t")[1]: x.split("\t")[2] for x in meta.content.decode().splitlines()}
            rows = [r for r in spec["samples"] if r["lang"] == lang]
            pending = {r["source"]: r for r in rows if not (root / r["name"]).exists()}
            if pending:
                with client.stream("GET", base + "audio/test.tar.gz",
                                   headers={"Range": "bytes=0-8388607"}) as response:
                    if response.status_code != 206:
                        raise RuntimeError("Test archive requires HTTP range support")
                    import io
                    buf = io.BytesIO()
                    for part in response.iter_bytes():
                        if buf.tell() + len(part) > 8388608:
                            raise ValueError("Unexpected archive size")
                        buf.write(part)
                    buf.seek(0)
                    with tarfile.open(fileobj=buf, mode="r|gz") as archive:
                        for member in archive:
                            if member.name not in pending:
                                continue
                            row = pending.pop(member.name)
                            if not member.isfile() or member.size > 1150000:
                                raise ValueError("Unexpected member")
                            data = archive.extractfile(member).read()
                            if hashlib.sha256(data).hexdigest() != row["sha"]:
                                raise ValueError("Public audio mismatch")
                            (root / row["name"]).write_bytes(data)
                            if not pending:
                                break
            for row in rows:
                verify(root / row["name"], row["sha"])
                row["ref"] = refs[row["name"]]
                if hashlib.sha256(row["ref"].encode()).hexdigest() != row["text_sha256"]:
                    raise ValueError("Unexpected transcript")
            (root / (lang + ".json")).write_text(
                json.dumps(dict(rev=spec["revision"], rows=rows)), encoding="utf8")


def models(cache):
    from huggingface_hub import hf_hub_download
    for entry in json.loads(REGISTRY.read_text())["models"]:
        folder = cache / entry["revision"]
        for name, info in entry["files"].items():
            path = folder / name
            if not path.exists():
                hf_hub_download(entry["repository"], name, revision=entry["revision"],
                                local_dir=folder, token=False)
            verify(path, info["sha256"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("fixtures", type=Path)
    p.add_argument("--models", type=Path, help="Opt in to pinned model downloads")
    args = p.parse_args()
    public(args.fixtures)
    synthesize(args.fixtures)
    if args.models:
        models(args.models)
