from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from spi500_client import Spi500Client, Spi500Error, Spi500SessionBusyError, TestStateSample
from spi500_client.logging_utils import setup_logging
from spi500_client.protocol import (
    DEFAULT_POST_OUTPUT_SELECT_DELAY_S,
    DEFAULT_POST_STARTUP_DELAY_S,
    CurrentTestParameters,
)
from spi500_client.tooling import add_spi500_arguments, resolve_spi500_tool_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run a direct SPI500 current test without loading a named profile file. "
            "All test parameters are provided by CLI flags."
        )
    )
    parser.add_argument("--phase", type=int, required=True, help="Logical test phase index.")
    parser.add_argument("--current", type=float, required=True, help="Current in amperes.")
    parser.add_argument(
        "--duration-ms", type=float, required=True, help="Injection duration in milliseconds."
    )
    parser.add_argument(
        "--output-channel", type=int, required=True, help="Physical SPI500 output channel."
    )
    parser.add_argument("--tap", type=int, default=1, help="OTAP tap value. Default: 1")
    parser.add_argument(
        "--num-boosters", type=int, default=0, help="Number of boosters for OTAP. Default: 0"
    )
    parser.add_argument(
        "--booster-mode", choices=["P", "S"], default="P", help="Booster mode for OTAP. Default: P"
    )
    parser.add_argument(
        "--tripmode", default=None, help="Optional TRIPMODE payload sent before APPLYI."
    )
    parser.add_argument(
        "--max-current", type=float, default=None, help="Optional MAXI limit in amperes."
    )
    parser.add_argument("--range-value", type=int, default=None, help="Optional fixed RA value.")
    parser.add_argument(
        "--range-from-current", type=float, default=None, help="Optional RA,FromI current value."
    )
    parser.add_argument(
        "--test-command-timeout",
        type=float,
        default=None,
        help="Override command timeout for test execution only.",
    )
    parser.add_argument(
        "--test-poll-interval",
        type=float,
        default=None,
        help="Override test polling interval only.",
    )
    parser.add_argument(
        "--test-timeout", type=float, default=None, help="Override overall test timeout only."
    )
    parser.add_argument(
        "--test-name", default="spi500_current_cli", help="Name reported in the JSON response."
    )
    parser.add_argument(
        "--collect-sample-log", action="store_true", help="Include QSmpl sample log in the result."
    )
    parser.add_argument(
        "--skip-output-preselect",
        dest="preselect_output_before_sequence",
        action="store_false",
        default=True,
        help="Skip the validated OTAP preselect step before the test program.",
    )
    parser.add_argument(
        "--post-startup-delay",
        type=float,
        default=DEFAULT_POST_STARTUP_DELAY_S,
        help=(
            "Delay after session startup before the test program. "
            f"Default: {DEFAULT_POST_STARTUP_DELAY_S}"
        ),
    )
    parser.add_argument(
        "--post-output-select-delay",
        type=float,
        default=DEFAULT_POST_OUTPUT_SELECT_DELAY_S,
        help=(
            "Delay after the validated OTAP preselect step. "
            f"Default: {DEFAULT_POST_OUTPUT_SELECT_DELAY_S}"
        ),
    )
    return add_spi500_arguments(
        parser,
        include_poll_interval=True,
        include_line_input_mode=True,
    )


ProgressMode = Literal["off", "verbose", "current_only"]


def build_progress_reporter(*, mode: ProgressMode) -> Callable[[TestStateSample], None]:
    last_state = ""
    last_emit_at = 0.0

    def _report(sample: TestStateSample) -> None:
        nonlocal last_state, last_emit_at
        if mode == "off":
            return
        now = time.monotonic()
        should_emit = sample.state != last_state or (now - last_emit_at) >= 0.5
        if not should_emit:
            return
        if mode == "current_only":
            current_value = sample.sac if sample.sac is not None else sample.ac
            current_text = "-" if current_value is None else f"{current_value:.3f}A"
            print(f"I={current_text} t={sample.elapsed_s or 0.0:.3f}s", flush=True)
        else:
            print(
                (
                    f"Sample state={sample.state} "
                    f"elapsed={sample.elapsed_s or 0.0:.3f}s "
                    f"ac={'-' if sample.ac is None else f'{sample.ac:.3f}'} "
                    f"sac={'-' if sample.sac is None else f'{sample.sac:.3f}'}"
                ),
                flush=True,
            )
        last_state = sample.state
        last_emit_at = now

    return _report


def resolve_progress_mode(args: argparse.Namespace) -> ProgressMode:
    if getattr(args, "current_only", False):
        return "current_only"
    if getattr(args, "verbose", False):
        return "verbose"
    return "off"


def build_current_test_parameters(
    args: argparse.Namespace, *, line_input_mode: int
) -> Dict[str, Any]:
    if args.phase < 1:
        raise ValueError("--phase must be >= 1.")
    if args.current <= 0.0:
        raise ValueError("--current must be > 0.")
    if args.duration_ms <= 0.0:
        raise ValueError("--duration-ms must be > 0.")
    if args.output_channel < 1:
        raise ValueError("--output-channel must be >= 1.")
    if args.post_startup_delay < 0.0:
        raise ValueError("--post-startup-delay must be >= 0.")
    if args.post_output_select_delay < 0.0:
        raise ValueError("--post-output-select-delay must be >= 0.")
    if args.range_value is not None and args.range_from_current is not None:
        raise ValueError("Use only one of --range-value or --range-from-current.")

    parameters: Dict[str, Any] = {
        "phase": args.phase,
        "current": args.current,
        "duration_ms": args.duration_ms,
        "tap": args.tap,
        "output_channel": args.output_channel,
        "num_boosters": args.num_boosters,
        "booster_mode": args.booster_mode,
        "line_input_mode": line_input_mode,
    }
    if args.tripmode:
        parameters["tripmode"] = args.tripmode
    if args.max_current is not None:
        parameters["max_current"] = args.max_current
    if args.range_value is not None:
        parameters["range_value"] = args.range_value
    if args.range_from_current is not None:
        parameters["range_from_current"] = args.range_from_current
    if args.test_command_timeout is not None:
        parameters["test_command_timeout"] = args.test_command_timeout
    if args.test_poll_interval is not None:
        parameters["test_poll_interval"] = args.test_poll_interval
    if args.test_timeout is not None:
        parameters["test_timeout"] = args.test_timeout
    if args.collect_sample_log:
        parameters["collect_sample_log"] = True
    if args.preselect_output_before_sequence:
        parameters["preselect_output_before_sequence"] = True
    if args.post_startup_delay is not None:
        parameters["post_startup_delay_s"] = args.post_startup_delay
    if args.post_output_select_delay is not None:
        parameters["post_output_select_delay_s"] = args.post_output_select_delay
    return parameters


def _split_runtime_parameters(parameters: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    payload = dict(parameters)
    runtime = {
        "line_input_mode": int(payload.pop("line_input_mode", 240)),
        "command_timeout": payload.pop("test_command_timeout", None),
        "poll_interval": payload.pop("test_poll_interval", None),
        "test_timeout": payload.pop("test_timeout", None),
    }
    return payload, runtime


def _result_payload(
    result: Any, *, parameters: Dict[str, Any], settings: Any, test_name: str
) -> Dict[str, Any]:
    payload = result.to_dict()
    return {
        "ok": True,
        "operation": "spi500_current_test",
        "target": settings.target,
        "config_file": settings.config_file,
        "test_name": test_name,
        "parameters": parameters,
        "result": {
            "equip": "spi500",
            "test_name": test_name,
            "success": bool(payload.get("success")),
            "final_state": payload.get("final_state"),
            "result": payload,
            "raw": payload.get("last_raw_response"),
            "history": payload.get("history", []),
            "warnings": payload.get("notes", []),
        },
    }


def main() -> int:
    args = build_parser().parse_args()
    settings = resolve_spi500_tool_settings(args)
    progress_mode = resolve_progress_mode(args)
    console_level = logging.WARNING if settings.current_only else None
    logger = setup_logging(
        verbose=settings.verbose,
        log_file=settings.log_file,
        console_level=console_level,
    )
    try:
        parameters = build_current_test_parameters(args, line_input_mode=settings.line_input_mode)
        request_parameters, runtime = _split_runtime_parameters(parameters)
        with Spi500Client(
            settings.host,
            settings.port,
            connect_timeout=settings.connect_timeout,
            command_timeout=settings.command_timeout,
            poll_interval=settings.poll_interval,
            logger=logger,
            session_log_path=settings.session_log,
        ) as client:
            client.initialize_ethernet_session(
                line_input_mode=runtime["line_input_mode"],
                timeout=runtime["command_timeout"],
            )
            result = client.run_current_test(
                CurrentTestParameters(**request_parameters),
                command_timeout=runtime["command_timeout"],
                poll_interval=runtime["poll_interval"],
                test_timeout=runtime["test_timeout"],
                on_sample=build_progress_reporter(mode=progress_mode),
            )
    except Spi500SessionBusyError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "operation": "spi500_current_test",
                    "target": settings.target,
                    "error": str(exc),
                    "hint": "Close the previous SPI500 client/session and retry.",
                },
                indent=2,
            )
        )
        return 2
    except (Spi500Error, ValueError) as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "operation": "spi500_current_test",
                    "target": settings.target,
                    "error": str(exc),
                },
                indent=2,
            )
        )
        return 1

    if not settings.current_only:
        print(
            json.dumps(
                _result_payload(
                    result, parameters=parameters, settings=settings, test_name=args.test_name
                ),
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
