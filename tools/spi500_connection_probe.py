import argparse

from tools.spi500_probe_common import add_common_arguments, resolve_probe_settings, run_probe


def main() -> int:
    parser = add_common_arguments(
        argparse.ArgumentParser(
            description=(
                "SPI500 Ethernet connection probe. "
                "Uses config/spi500_hosts.ini and [spi500.default] unless overridden."
            )
        )
    )
    args = parser.parse_args()
    settings = resolve_probe_settings(args)
    return run_probe(
        settings=settings,
        operation_name="connection_probe",
        operation=lambda client, init_result: {"status": "initialized"},
    )


if __name__ == "__main__":
    raise SystemExit(main())
