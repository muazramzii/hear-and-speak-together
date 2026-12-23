"""Deterministic speech test signals only. No recordings, user text or device input."""
import subprocess
import sys
from pathlib import Path

PROMPTS = {
    "en": ["cat", "dog", "fish", "banana", "apple", "elephant",
           "The cat is sleeping.", "I like to read books."],
    "ms": ["kucing", "anjing", "ikan", "pisang", "epal", "gajah",
           "Kucing itu sedang tidur.", "Saya suka membaca buku."],
}


def synthesize(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for lang, prompts in PROMPTS.items():
        for index, prompt in enumerate(prompts):
            name = folder / f"{lang}{index}.wav"
            subprocess.run(["espeak-ng", "-v", "ms" if lang == "ms" else "en-us",
                            "-s", "145", "-w", str(name), prompt], check=True)


if __name__ == "__main__":
    synthesize(Path(sys.argv[1]))
