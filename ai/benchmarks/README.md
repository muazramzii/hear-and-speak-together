# Reproduce the Whisper comparison

[Results](../../docs/ai/WHISPER_BENCHMARK.md) · [Model inventory](../../docs/models/registry.json)

The harness uses no Django settings, API credentials or user data. Run from this directory. Use Docker for a clean CPU test environment. The pinned Linux dependency lock is independent of the backend virtual environment. The application, its database and serving model do not need to be running.

## Quick checks

```sh
python -m unittest discover -v
docker compose config -q
docker compose build bench
docker compose run --rm bench python -m unittest discover -v
```

The tests need only the Python standard library. The separate image build needs package registry access. Only allowlisted benchmark code, the registry and pinned packages enter the image. Models never enter a build layer.

## Extended CPU run

Only the preparation command requires network access after building. It retrieves the exact public FLEURS test sources from the pinned manifest, synthesizes fixed eSpeak NG prompts and obtains pinned weights if absent. Allow roughly 635 MB for the two snapshots plus the image, package cache and test inputs. No training data is requested. Use an empty results directory for each experiment.

```sh
docker compose run --rm prepare
docker compose run --name hs-measure bench
docker cp hs-measure:/results ./measured
docker rm hs-measure
```

The two services share named model and fixture volumes. The offline worker has a read-only root filesystem, a writable temporary directory and results volume, no network and no GPU by default. The preparation service writes to the model cache. To use existing snapshots without downloading weights, run the steps below instead. A snapshot referencing relative symlinks needs its parent model folder including blobs available to Docker. Never mount an entire home directory, credentials or an application media folder. A raw result includes public reference text and hypotheses. Keep it in a private temporary directory outside Git and publish only the four report files.

## Existing local weights

Use Python 3.12 and eSpeak NG 1.51 on PATH, or generate only the fixtures in the image. The Linux lock uses Python wheels. On Windows install compatible wheels for the same versions. For accurate comparisons use the same machine, power plan, software, fixtures and thread count. Set BASE and SMALL to the respective verified snapshot directories from the registry, FIXTURES and RAW to fresh directories outside the checkout. These shell examples use POSIX syntax.

```sh
python prepare.py "$FIXTURES"
python run.py base "$BASE" "$FIXTURES" "$RAW"
python run.py small "$SMALL" "$FIXTURES" "$RAW"
python report.py "$RAW" ./measured
```

On a compatible GPU verify that CTranslate2 reports CUDA INT8, then run Base with the same arguments plus `--device cuda` in a fresh output directory. The first decode is the required library probe. Stop if it fails. Only then run Small with the same device and output directory, monitor process VRAM with the driver tools during both runs and regenerate the comparison. The CPU image does not install CUDA. No GPU results were recorded on the original machine.

## Measurement contract

- Beam size 5, temperature 0, explicit language, VAD on, previous text off, no answer hints. Ignore blank segments and no-speech probability ≥0.6. The deterministic temperature is fixed for this experiment. Times include decoding, VAD, segment consumption and input validation. They exclude network, preprocessing, persistence and scoring.
- Four clean human clips per language. Eight fixed synthetic prompts per language. For prompt indexes 2 and 6, generate −30 dB quiet speech, seeded Gaussian noise at nominal 10 dB SNR, hard clipping at four times peak-normalizing gain, and 0.8× / 1.25× resampled playback with corresponding pitch change. Use the reference and the next distinct word as separate correct and wrong targets. No wrong target is fed into decoding.
- The preparer verifies source hashes. The reporter rejects unpaired model inputs, different thread counts or different decoder settings. Confirm run revisions, software versions and hardware before comparing a new report. A changed eSpeak engine can alter the audio. Normalization, denominators, limitations and controls are detailed in the results document.
- The manually dispatched workflow builds this same CPU harness and uploads only reports for 14 days. It becomes selectable from Actions after the workflow reaches the default branch. No model publication, automatic promotion, migrations or production deployment occur.
