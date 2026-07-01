from __future__ import annotations

import argparse

from tools.spi500_probe_common import add_common_arguments, resolve_probe_settings, run_probe


def main() -> int:
    parser = add_common_arguments(
        argparse.ArgumentParser(
            description=(
                "SPI500 session-status probe. "
                "Uses config/spi500_hosts.ini and [spi500.default] unless overridden."
            )
        )
    )
    args = parser.parse_args()
    settings = resolve_probe_settings(args)
    return run_probe(
        settings=settings,
        operation_name="qry",
        operation=lambda client, init_result: {
            "note": (
                "Using the validated ';' session status shape captured during initialization "
                "instead of sending 'QRY;' on the Ethernet session."
            ),
            "status": init_result["idle_after"].to_dict(),
        },
    )


if __name__ == "__main__":
    raise SystemExit(main())
