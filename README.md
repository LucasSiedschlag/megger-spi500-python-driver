# Megger SPI500 Python Driver

Python 3.9+ communication driver and bench tooling for Megger SPI500 current injection test set automation.

This repository is SPI500-only. It was extracted from the broader Megger automation workspace after the SPI500 flow was validated on real hardware. It provides:

- a synchronous TCP client for the SPI500 ASCII protocol;
- parser/model helpers for `QCFG`, `QRY`, `QRECLOSE`, and sample logs;
- fixed-current and curve-test execution helpers;
- CLI tools for connection probes and current injections;
- bench evidence under `docs/spi500_logs/`.

For development details, see [README_DEV.md](README_DEV.md).

## Bench-validated behavior

The current-test flow follows the behavior validated on the physical SPI500:

1. Connect to the SPI500 TCP session.
2. Query idle/config/status and set the line input mode.
3. Send `su;` to match the official Ethernet startup path.
4. Wait `0.2 s` after startup.
5. Preselect the physical output with `OTAP,<output>,0,P,0;`.
6. Use no extra post-preselect delay by default.
7. Send the current test program.
8. Poll active tests with `QRECLOSE;`.
9. Send best-effort `su;` while closing to release the session.

Bench runs on 2026-06-30 confirmed that the extra post-preselect settling delay is not required, so `post_output_select_delay_s` defaults to `0.0`.

## Requirements

- Python `>=3.9`
- Operational baseline: Python `3.9.9`
- No runtime third-party dependencies
- For development checks: `ruff` and `mypy`

## Install for development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .[dev]
```

If you are using another virtualenv, pass it to Make with `PYTHON=/path/to/python`.

## Configuration

Copy the example target configuration:

```bash
cp config/spi500_hosts.example.ini config/spi500_hosts.ini
```

Typical entry:

```ini
[spi500.default]
host = 192.168.1.10
port = 8000
connect_timeout = 3.0
command_timeout = 2.0
poll_interval = 0.05
line_input_mode = 240
```

Tool argument precedence:

1. CLI flags, such as `--host`, `--port`, `--timeout`, `--line-input-mode`;
2. values in `config/spi500_hosts.ini`;
3. embedded technical defaults.

## Python API

Use `run_simple_current_test()` for normal application integration. It initializes Ethernet and applies the validated output-preselect defaults.

```python
from spi500_client import Spi500Client

with Spi500Client("192.168.1.10", port=8000) as client:
    result = client.run_simple_current_test(
        phase=1,
        current=500.0,
        max_time_s=0.5,
        output_channel=1,
        parameter_overrides={
            "max_current": 575.0,
            "range_from_current": 575.0,
        },
    )

print(result.final_state)
print(result.measured_current_sac)
```

Use `run_current_test(CurrentTestParameters(...))` when you need full control over the command sequence:

```python
from spi500_client import CurrentTestParameters, Spi500Client

params = CurrentTestParameters(
    phase=1,
    current=500.0,
    duration_ms=500.0,
    output_channel=1,
    max_current=575.0,
    range_from_current=575.0,
    preselect_output_before_sequence=True,
    post_startup_delay_s=0.2,
    post_output_select_delay_s=0.0,
)

with Spi500Client("192.168.1.10", port=8000) as client:
    client.initialize_ethernet_session(line_input_mode=240)
    result = client.run_current_test(params)
```

## CLI usage

Run tools as Python modules from the repository root.

Connection probe:

```bash
python3 -m tools.spi500_connection_probe --target default --verbose
```

Idle status probe:

```bash
python3 -m tools.spi500_qry_probe --target default --verbose
```

QRECLOSE probe:

```bash
python3 -m tools.spi500_qreclose_probe --target default --verbose
```

Direct fixed-current test:

```bash
python3 -m tools.spi500_run_current_test   --target default   --phase 1   --current 50   --duration-ms 500   --output-channel 1   --tripmode 0,8,5   --max-current 57.5   --range-from-current 57.5   --current-only
```

Useful current-test flags:

- `--output-channel <n>`: physical SPI500 output selected through `OTAP`;
- `--current-only`: compact real-time current output;
- `--collect-sample-log`: include `QSmpl` diagnostics in the result;
- `--session-log <path>`: write raw TX/RX JSONL traffic;
- `--skip-output-preselect`: disable the validated preselect path;
- `--post-startup-delay <seconds>`: default `0.2`;
- `--post-output-select-delay <seconds>`: default `0.0`.

## Physical output mapping

Physical output selection appears in the first `OTAP,<output>,...` parameter and in final responses as `OT:<n>`.

Observed mapping:

| CLI output | Command shape | Physical output |
|---:|---|---|
| `1` | `OTAP,1,0,P,0;` | `500 A (2500 A Max) Bus` |
| `2` | `OTAP,2,0,P,0;` | `125 A (500 A Max) Camlock` |
| `3` | `OTAP,3,0,P,0;` | `25 A (100 A Max) Binding` |

This repository does not drive an external switchbox. SPI500 operation is direct-output only.

## Makefile workflow

Common development workflow:

```bash
make install-dev
make check
make build
```

Targets:

```bash
make test       # unit tests
make lint       # ruff check
make format     # ruff format + autofix
make typecheck  # mypy
make check      # test + lint + typecheck
make build      # build wheel into dist/
make clean      # remove generated artifacts
```

Manual bench convenience targets:

```bash
make bench-50a
make bench-100a
make bench-460a-trip
make bench-1000a-trip
```

## Manual bench validation

The standalone repository was validated against the physical SPI500 on 2026-06-30 using phase 1, output channel 1, no booster, no switchbox.

| Test | Expected | Observed |
|---|---|---|
| `50 A / 500 ms` | complete without trip | `DONE`, SAC `50.14 A`, device time `638.3 ms` |
| `100 A / 2 s` | complete without trip | `DONE`, SAC `99.95 A`, device time `2.193 s` |
| `460 A / 5 s` | trip around `2.5 s` | trip record at `2525.6 ms`, `459.1 A` |
| `1000 A / 500 ms` | trip around `200 ms` | trip record at `207.5 ms`, `968.1 A` |

Session logs from that validation were written under `/tmp/standalone_spi500_*.jsonl` on the bench machine.

## Project structure

```text
spi500_client/          Python package
  client.py             TCP client and high-level test flow
  protocol.py           Command builders and current-test parameters
  parser.py             Response parsers
  models.py             Typed response/result models
  curve.py              Curve execution helpers
  tooling.py            Shared CLI configuration helpers

tools/                  CLI entry points
tests/                  Unit tests
docs/                   Protocol notes and bench logs
config/                 Example target configuration
```

## Tests and checks

```bash
python3 -m unittest discover -s tests -v
python3 -m ruff check spi500_client tests tools
python3 -m mypy
python3 -m pip wheel --no-deps --no-build-isolation -w dist .
```

Current coverage includes:

- protocol command normalization and sequence assembly;
- `QCFG`, `QRY`, `QRECLOSE`, and `QSmpl` parsing;
- socket response framing and idle-gap reads;
- fixed-current test flow without real hardware;
- CLI argument/config resolution;
- build packaging through `pyproject.toml`.

## Protocol notes

- Main active-test polling uses `QRECLOSE;`.
- `;` is the most reliable out-of-test session status query.
- Final response can arrive outside the regular `QRECLOSE` loop; the client performs an additional pending read.
- `WAIT` can arrive with trailing spaces, for example `WAIT `.
- Logs and docs contain both `WAVDEC` and `WAVEDEC`; bench logs use `WAVEDEC`, so this package emits `WAVEDEC`.
- Known abort diagnostics include:
  - `Error:26` / `ZeroCurrentTrip`: no measurable current / open circuit;
  - `Error:22` or `Error:24` with `IonWrongTap` / `OtherChanAdc`: current detected on another output.

## Documentation

- [SPI500 client guide](docs/SPI500_CLIENT_GUIDE.md)
- [Communication notes](docs/COMMUNICATION.md)
- [Bench logs](docs/spi500_logs/)
- [Developer notes](README_DEV.md)

## Current limitations

- Synchronous API only; no `async` interface.
- No automatic reconnect policy beyond explicit new sessions.
- No external switchbox support.
- Unit tests do not energize real hardware.
- Some protocol behavior is inferred from bench logs rather than official public protocol tables.
