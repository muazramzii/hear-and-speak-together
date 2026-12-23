# Changelog

## Unreleased

- Added a standalone bilingual Base versus Small CPU INT8 benchmark, pinned snapshot inventory, Docker Compose reproduction, public and synthetic input checks, comparative metrics and charts.
- Added offline regression checks and benchmark security checks to Tests, plus manual extended benchmarks.
- Applied the existing Dart formatter to files failing the previous formatting check.
- No application model switch, API change or schema migration. CUDA inference was unavailable on the benchmark host. See [results and limitations](docs/ai/WHISPER_BENCHMARK.md).
