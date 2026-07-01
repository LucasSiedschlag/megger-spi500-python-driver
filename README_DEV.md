# SPI500 Driver Development

## Scope

This repository is SPI500-only. It intentionally excludes SMRT46 code and the old shared service layer.

## Validation

Preferred Makefile workflow:

```bash
make check
make build
```

Equivalent direct commands:

```bash
python3 -m unittest discover -s tests -v
.venv/bin/python -m ruff check spi500_client tests tools
.venv/bin/python -m mypy
.venv/bin/python -m pip wheel --no-deps --no-build-isolation -w dist .
```

## Real bench smoke test

```bash
python3 -m tools.spi500_run_current_test \
  --target default \
  --phase 1 \
  --current 5 \
  --duration-ms 100 \
  --output-channel 1 \
  --current-only
```

Keep bench evidence under `docs/spi500_logs/`.
