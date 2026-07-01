from __future__ import annotations

import argparse
import configparser
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional


@dataclass
class Spi500ToolSettings:
    host: str
    port: int
    connect_timeout: float
    command_timeout: float
    poll_interval: float
    line_input_mode: int
    verbose: bool
    current_only: bool
    target: str = "default"
    config_file: str = "config/spi500_hosts.ini"
    log_file: Optional[str] = None
    session_log: Optional[str] = None


def load_ini_section(path: str, section: str) -> Dict[str, str]:
    config_path = Path(path)
    if not config_path.exists():
        return {}
    parser = configparser.ConfigParser()
    parser.read(config_path, encoding="utf-8")
    if not parser.has_section(section):
        return {}
    return {key: value for key, value in parser.items(section)}


def add_spi500_arguments(
    parser: argparse.ArgumentParser,
    *,
    include_poll_interval: bool = True,
    include_line_input_mode: bool = False,
) -> argparse.ArgumentParser:
    parser.add_argument(
        "--config-file",
        default="config/spi500_hosts.ini",
        help="INI file with named SPI500 targets such as [spi500.default].",
    )
    parser.add_argument(
        "--target",
        default="default",
        help="Target name loaded from [spi500.<target>] in --config-file.",
    )
    parser.add_argument("--host", help="Override the SPI500 host or IP for this run.")
    parser.add_argument("--port", type=int, help="Override the SPI500 TCP port for this run.")
    parser.add_argument("--connect-timeout", type=float, help="Override the TCP connect timeout.")
    parser.add_argument("--timeout", type=float, help="Override the SPI500 command timeout.")
    if include_poll_interval:
        parser.add_argument(
            "--poll-interval",
            type=float,
            help="Override the SPI500 poll interval.",
        )
    if include_line_input_mode:
        parser.add_argument(
            "--line-input-mode",
            type=int,
            help="Override the SPI500 LineInputMode used during initialization.",
        )
    parser.add_argument("--log-file", help="Write human-readable logs to this file.")
    parser.add_argument("--session-log", help="Write raw session JSONL to this file.")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument(
        "--current-only",
        action="store_true",
        help="Show only realtime current readings on stdout.",
    )
    return parser


def resolve_spi500_tool_settings(
    args: argparse.Namespace,
    *,
    require_line_input_mode: bool = False,
) -> Spi500ToolSettings:
    config = load_ini_section(args.config_file, f"spi500.{args.target}")

    host = args.host or config.get("host")
    if not host:
        raise SystemExit(
            "SPI500 host is required. Use --host, set host in "
            f"[spi500.{args.target}] inside {args.config_file}."
        )

    line_input_mode = getattr(args, "line_input_mode", None)
    if line_input_mode is None:
        line_input_mode = int(config.get("line_input_mode", "240"))
    if require_line_input_mode and line_input_mode is None:
        raise SystemExit("SPI500 line input mode is required.")

    poll_interval_arg = getattr(args, "poll_interval", None)
    poll_interval = (
        poll_interval_arg
        if poll_interval_arg is not None
        else float(config.get("poll_interval", "0.05"))
    )

    return Spi500ToolSettings(
        host=host,
        port=args.port if args.port is not None else int(config.get("port", "8000")),
        connect_timeout=(
            args.connect_timeout
            if args.connect_timeout is not None
            else float(config.get("connect_timeout", "3.0"))
        ),
        command_timeout=args.timeout
        if args.timeout is not None
        else float(config.get("command_timeout", "2.0")),
        poll_interval=poll_interval,
        line_input_mode=int(line_input_mode),
        verbose=args.verbose,
        current_only=bool(getattr(args, "current_only", False)),
        target=args.target,
        config_file=args.config_file,
        log_file=args.log_file or _optional_env_value(config.get("log_file")),
        session_log=args.session_log or _optional_env_value(config.get("session_log")),
    )


def _optional_env_value(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
