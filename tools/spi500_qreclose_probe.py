from __future__ import annotations

import argparse

from tools.spi500_probe_common import add_common_arguments, resolve_probe_settings, run_probe


def _probe_qreclose(client, init_result):
    from spi500_client import Spi500TimeoutError

    try:
        return {
            "note": "QRECLOSE is meaningful primarily during an active SPI500 test.",
            "status": client.qreclose().to_dict(),
        }
    except Spi500TimeoutError:
        return {
            "note": (
                "QRECLOSE did not respond within the configured timeout. "
                "This is expected on the validated Ethernet workflow when no test is active."
            ),
            "status": None,
        }


def main() -> int:
    parser = add_common_arguments(
        argparse.ArgumentParser(
            description=(
                "SPI500 QRECLOSE probe. "
                "Uses config/spi500_hosts.ini and [spi500.default] unless overridden."
            )
        )
    )
    args = parser.parse_args()
    settings = resolve_probe_settings(args)
    return run_probe(
        settings=settings,
        operation_name="qreclose",
        operation=_probe_qreclose,
    )


if __name__ == "__main__":
    raise SystemExit(main())
