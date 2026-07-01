from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from spi500_client import Spi500Client, Spi500Error, Spi500SessionBusyError
from spi500_client.logging_utils import setup_logging
from spi500_client.tooling import add_spi500_arguments, resolve_spi500_tool_settings


def add_common_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    return add_spi500_arguments(parser, include_poll_interval=False, include_line_input_mode=True)


def resolve_probe_settings(args: argparse.Namespace) -> dict[str, Any]:
    settings = resolve_spi500_tool_settings(args, require_line_input_mode=True)
    return {
        "target": settings.target,
        "config_file": settings.config_file,
        "host": settings.host,
        "port": settings.port,
        "connect_timeout": settings.connect_timeout,
        "timeout": settings.command_timeout,
        "line_input_mode": settings.line_input_mode,
        "logger": setup_logging(verbose=settings.verbose, log_file=settings.log_file),
        "session_log": settings.session_log,
    }


def run_probe(
    *,
    settings: dict[str, Any],
    operation_name: str,
    operation,
) -> int:
    try:
        with Spi500Client(
            settings["host"],
            settings["port"],
            connect_timeout=settings["connect_timeout"],
            command_timeout=settings["timeout"],
            logger=settings["logger"],
            session_log_path=settings["session_log"],
        ) as client:
            init_result = client.initialize_ethernet_session(
                line_input_mode=settings["line_input_mode"],
                timeout=settings["timeout"],
            )
            payload = operation(client, init_result)
    except Spi500SessionBusyError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": str(exc),
                    "hint": (
                        "The SPI500 accepted TCP but reported an existing active session. "
                        "Close the previous client or power-cycle the Ethernet session, then retry."
                    ),
                },
                indent=2,
            )
        )
        return 2
    except Spi500Error as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    print(
        json.dumps(
            {
                "ok": True,
                "operation": operation_name,
                "target": settings["target"],
                "config_file": settings["config_file"],
                "host": settings["host"],
                "port": settings["port"],
                "line_input_mode": settings["line_input_mode"],
                "initialize": {
                    "idle_before": cast(Any, init_result["idle_before"]).to_dict(),
                    "config": cast(Any, init_result["config"]).to_dict(),
                    "idle_after": cast(Any, init_result["idle_after"]).to_dict(),
                    "line_input": cast(Any, init_result["line_input"]).to_dict(),
                    "startup": cast(Any, init_result["startup"]).to_dict(),
                },
                "result": payload,
            },
            indent=2,
        )
    )
    return 0
