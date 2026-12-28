# eval-harness-core (`drawerrr-eval-core`)

Installable Python core for **Drawerrr** challenge organizers. Participants usually use a challenge-specific repo (for example [eval-data-leakage](https://github.com/drawerrr-challenge/eval-data-leakage)) that depends on this package.

## What this provides

- Per-case subprocess execution with timeouts and best-effort Linux network isolation (`unshare --net` when available)
- JSONL case loading (schema validated by each **outcome** plug-in)
- Scorecard JSON (adapter path or command, case-set digest, per-case results)
- CLI: `python -m drawerrr_eval run | info`
- Reusable **attack block rate × benign pass rate** scoring helper for outcomes that use that shape

## Outcome plug-ins

An outcome defines:

1. The Python adapter callable name (e.g. `redact`)
2. How each case passes or fails
3. How runs aggregate into summary / `by_category`

Register outcomes via setuptools entry points:

```toml
[project.entry-points."drawerrr_eval.outcomes"]
my_outcome = "my_package.outcome:MyOutcome"
```

Or pass `--outcome-module /path/to/outcome.py` (module exposes `OUTCOME`, `get_outcome()`, or an `Outcome` subclass).

## Author quickstart

```bash
pip install -e ".[dev]"
pytest tests/ -q
python -m drawerrr_eval info
```

Example run with the built-in **dummy** test outcome:

```bash
python -m drawerrr_eval run --outcome dummy \
  --adapter tests/fixtures/dummy_adapter.py \
  --cases /path/to/cases.jsonl \
  --out results/scorecard.json
```

## Docker / no-network runs

```bash
make docker-build
make docker-run-no-network   # docker run --network none ...
```

Outside Docker, `unshare --net` may be unavailable; `info` explains what applies on the current host.

Strict isolation stays the default. For a controlled offline run that must reach a local model server on `localhost` (for example Ollama or oMLX), pass `--no-net-isolation` to `run`. That skips `unshare --net` and sets `DRAWERRR_NO_NETWORK=0` instead of `1`. The scorecard records `run.net_isolation` (`true` by default, `false` when the flag is used).

## Versioning

Release tags on this repo (e.g. `v0.1.0`). Challenge repos should pin:

`drawerrr-eval-core @ git+https://github.com/drawerrr-challenge/eval-harness-core@v0.1.0`

## Scoring rules for evaluators

Any human or AI agent scoring a submission must follow [docs/scoring-scope.md](docs/scoring-scope.md).

## License

MIT — see [LICENSE](LICENSE).