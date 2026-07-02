from __future__ import annotations

import io
import json
import logging
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from unittest.mock import patch

from tools.spi500_run_current_test import build_current_test_parameters, main


class FakeClient:
    last_call = None

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None

    def initialize_ethernet_session(self, *, line_input_mode, timeout=None):
        self.line_input_mode = line_input_mode
        self.initialize_timeout = timeout

    def run_current_test(self, params, **kwargs):
        parameters = params.__dict__.copy()
        FakeClient.last_call = {
            "parameters": parameters,
            "kwargs": kwargs,
            "on_sample": kwargs.get("on_sample"),
        }

        class Result:
            success = True

            def to_dict(self):
                return {
                    "equip": "spi500",
                    "success": True,
                    "final_state": "TRIP",
                }

        return Result()


class Spi500RunCurrentTestToolTests(unittest.TestCase):
    def test_build_current_test_parameters_rejects_conflicting_range_flags(self) -> None:
        args = Namespace(
            phase=1,
            current=5.0,
            duration_ms=1000.0,
            output_channel=3,
            tap=1,
            num_boosters=0,
            booster_mode="P",
            tripmode=None,
            max_current=None,
            range_value=2,
            range_from_current=5.0,
            test_command_timeout=None,
            test_poll_interval=None,
            test_timeout=None,
            collect_sample_log=False,
            preselect_output_before_sequence=True,
            post_startup_delay=0.2,
            post_output_select_delay=0.0,
        )
        with self.assertRaises(ValueError):
            build_current_test_parameters(args, line_input_mode=240)

    def test_main_runs_service_and_prints_json(self) -> None:
        args = [
            "spi500_run_current_test.py",
            "--host",
            "192.168.0.10",
            "--phase",
            "1",
            "--current",
            "5.0",
            "--duration-ms",
            "1000",
            "--output-channel",
            "3",
            "--booster-mode",
            "S",
            "--collect-sample-log",
            "--test-name",
            "bench_spi500_current",
        ]
        output = io.StringIO()
        with patch("sys.argv", args):
            with patch(
                "tools.spi500_run_current_test.Spi500Client",
                FakeClient,
            ):
                with patch(
                    "tools.spi500_run_current_test.setup_logging",
                    return_value=logging.getLogger("test"),
                ):
                    with redirect_stdout(output):
                        exit_code = main()

        self.assertEqual(exit_code, 0)
        call = FakeClient.last_call
        self.assertIsNotNone(call)
        assert call is not None
        self.assertEqual(call["parameters"]["output_channel"], 3)
        self.assertEqual(call["parameters"]["booster_mode"], "S")
        self.assertTrue(call["parameters"]["collect_sample_log"])
        self.assertTrue(call["parameters"]["preselect_output_before_sequence"])
        self.assertEqual(call["parameters"]["post_startup_delay_s"], 0.2)
        self.assertEqual(call["parameters"]["post_output_select_delay_s"], 0.0)
        self.assertTrue(callable(call["on_sample"]))

        payload = json.loads(output.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["operation"], "spi500_current_test")
        self.assertEqual(payload["test_name"], "bench_spi500_current")
        self.assertEqual(payload["parameters"]["current"], 5.0)


if __name__ == "__main__":
    unittest.main()
