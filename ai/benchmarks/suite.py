"""Offline Compose entry point. Only aggregate outputs leave the container."""
import json
import subprocess
import sys
import tempfile

from run import REGISTRY


def main():
    with tempfile.TemporaryDirectory() as raw:
        for item in json.loads(REGISTRY.read_text())["models"]:
            name = item["repository"].split("faster-whisper-")[-1]
            if name in ("base", "small"):
                subprocess.run([sys.executable, "run.py", name, "/cache/" + item["revision"],
                                "/fixtures", raw], check=True)
        subprocess.run([sys.executable, "report.py", raw, "/results"], check=True)


if __name__ == "__main__":
    main()
