from __future__ import annotations

import argparse
import tempfile
import unittest
from pathlib import Path

from spi500_client.tooling import (
    add_spi500_arguments,
    load_ini_section,
    resolve_spi500_tool_settings,
)


class Spi500ToolingTests(unittest.TestCase):
    def test_load_ini_section_reads_named_spi500_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "spi500_hosts.ini"
            config_path.write_text(
                "\n".join(
                    [
                        "[spi500.default]",
                        "host = 169.254.0.10",
                        "port = 8123",
                        "command_timeout = 5.5",
                    ]
                ),
                encoding="utf-8",
            )

            loaded = load_ini_section(str(config_path), "spi500.default")

        self.assertEqual(loaded["host"], "169.254.0.10")
        self.assertEqual(loaded["port"], "8123")
        self.assertEqual(loaded["command_timeout"], "5.5")

    def test_resolve_spi500_tool_settings_reads_ini_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "spi500_hosts.ini"
            config_path.write_text(
                "\n".join(
                    [
                        "[spi500.default]",
                        "host = 169.254.0.10",
                        "port = 8123",
                        "connect_timeout = 4.0",
                        "command_timeout = 5.5",
                        "poll_interval = 0.2",
                        "line_input_mode = 245",
                        "log_file = logs/spi500.log",
                        "session_log = logs/session.jsonl",
                    ]
                ),
                encoding="utf-8",
            )
            parser = add_spi500_arguments(argparse.ArgumentParser(), include_line_input_mode=True)
            args = parser.parse_args(["--config-file", str(config_path)])
            settings = resolve_spi500_tool_settings(args, require_line_input_mode=True)

        self.assertEqual(settings.host, "169.254.0.10")
        self.assertEqual(settings.port, 8123)
        self.assertEqual(settings.connect_timeout, 4.0)
        self.assertEqual(settings.command_timeout, 5.5)
        self.assertEqual(settings.poll_interval, 0.2)
        self.assertEqual(settings.line_input_mode, 245)
        self.assertEqual(settings.log_file, "logs/spi500.log")
        self.assertEqual(settings.session_log, "logs/session.jsonl")

    def test_resolve_spi500_tool_settings_requires_cli_or_ini_host(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            parser = add_spi500_arguments(argparse.ArgumentParser(), include_line_input_mode=True)
            args = parser.parse_args(["--config-file", str(Path(temp_dir) / "missing.ini")])
            with self.assertRaises(SystemExit) as ctx:
                resolve_spi500_tool_settings(args, require_line_input_mode=True)

        self.assertIn("SPI500 host is required", str(ctx.exception))

    def test_cli_arguments_override_ini_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "spi500_hosts.ini"
            config_path.write_text(
                "\n".join(
                    [
                        "[spi500.default]",
                        "host = 169.254.0.10",
                        "port = 8123",
                        "line_input_mode = 245",
                    ]
                ),
                encoding="utf-8",
            )
            parser = add_spi500_arguments(argparse.ArgumentParser(), include_line_input_mode=True)
            args = parser.parse_args(
                [
                    "--config-file",
                    str(config_path),
                    "--host",
                    "10.0.0.5",
                    "--port",
                    "9000",
                    "--timeout",
                    "7.5",
                    "--poll-interval",
                    "0.01",
                    "--line-input-mode",
                    "241",
                    "--session-log",
                    "session.jsonl",
                ]
            )
            settings = resolve_spi500_tool_settings(args, require_line_input_mode=True)

        self.assertEqual(settings.host, "10.0.0.5")
        self.assertEqual(settings.port, 9000)
        self.assertEqual(settings.command_timeout, 7.5)
        self.assertEqual(settings.poll_interval, 0.01)
        self.assertEqual(settings.line_input_mode, 241)
        self.assertEqual(settings.session_log, "session.jsonl")
        self.assertIs(settings.current_only, False)

    def test_spi500_tool_settings_accept_current_only_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "spi500_hosts.ini"
            config_path.write_text("[spi500.default]\nhost = 169.254.0.10\n", encoding="utf-8")
            parser = add_spi500_arguments(argparse.ArgumentParser(), include_line_input_mode=True)
            args = parser.parse_args(
                [
                    "--config-file",
                    str(config_path),
                    "--current-only",
                ]
            )
            settings = resolve_spi500_tool_settings(args, require_line_input_mode=True)

        self.assertTrue(settings.current_only)


if __name__ == "__main__":
    unittest.main()
