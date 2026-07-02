# SPI500 Client Guide

This repository provides a Python communication driver and CLI tools for Megger SPI500 current injection test set automation.

## Install

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .[dev]
```

## Python API

Use `run_simple_current_test()` for normal client applications. It initializes the Ethernet session and applies the bench-validated output preselect defaults.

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
    print(result.to_dict())
```

Use `run_current_test(CurrentTestParameters(...))` only when you need full control over the SPI500 program sequence.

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

## CLI

Connection probe:

```bash
python3 -m tools.spi500_connection_probe --host 192.168.1.10 --verbose
```

Current test:

```bash
python3 -m tools.spi500_run_current_test \
  --host 192.168.1.10 \
  --phase 1 \
  --current 500 \
  --duration-ms 500 \
  --output-channel 1 \
  --max-current 575 \
  --range-from-current 575 \
  --current-only
```

With `config/spi500_hosts.ini`, you can use `--target default`. See `config/spi500_hosts.example.ini`.

## Validated sequence

The fixed-current helper and CLI use this bench-validated behavior by default:

1. Connect to SPI500 TCP port 8000.
2. Query idle/config/status and set line input mode.
3. Send `su;` startup command.
4. Wait 0.2 s after startup.
5. Preselect the physical output with `OTAP,<output>,0,P,0;`.
6. Use no extra post-preselect delay by default.
7. Send the current test sequence and poll with `QRECLOSE;`.
8. Send best-effort `su;` during close to release the Ethernet session.

## Result shape

`TestResult.to_dict()` includes:

- `success`
- `final_state`
- `total_time_s` / `t_real_s`
- `measured_current_ac`
- `measured_current_sac`
- `history`
- `sample_log` when enabled
- `final_status`

## Bench evidence

Keep raw SPI500 bench logs in `docs/spi500_logs/`. These logs are intentionally preserved as protocol evidence.
