from __future__ import annotations

import logging
import unittest
from typing import Any, cast
from unittest.mock import patch

from spi500_client import CurrentTestParameters
from spi500_client.client import Spi500Client
from spi500_client.curve import (
    Spi500CurvePointResult,
    Spi500CurveTestDefinition,
    Spi500CurveTestExecutor,
    Spi500CurveTestResult,
)
from spi500_client.exceptions import Spi500AbortError, Spi500SessionBusyError, Spi500TimeoutError
from spi500_client.models import TestStateSample


class RecordingSpi500Client(Spi500Client):
    def __init__(self) -> None:
        super().__init__("127.0.0.1", logger=logging.getLogger("test"))
        self.commands: list[str] = []
        self.sleeps: list[float] = []
        self.sample_log_index = 0
        self.poll_responses = [
            "APPLYI,DC_OFFSET,NDX:0,msAtTime:0.0,msTotalTime:0.0,AC:0.000,SAC:0.00,ExtV:0.000000,ExtI:0.000,Tap:0.100,Vin:239.1,LI:0.04,MaxTemp:0.00,Temps:0.00:0.00:0.00,msTIMES:,Currents:",
            "APPLYI,WAIT ,NDX:0,msAtTime:23.4,msTotalTime:125.3,AC:199.262,SAC:0.00,ExtV:0.000000,ExtI:0.000,Tap:0.100,Vin:239.2,LI:0.04,MaxTemp:0.00,Temps:0.00:0.00:0.00,msTIMES:,Currents:",
            "APPLYI,APPLY,NDX:0,msAtTime:149.0,msTotalTime:149.0,AC:499.047,SAC:500.00,ExtV:0.000000,ExtI:0.000,Tap:0.251,Vin:239.1,LI:0.04,MaxTemp:0.00,Temps:0.00:0.00:0.00,msTIMES:,Currents:",
        ]
        self.pending_response = "APPLYI:DONE ,MaxAC:500.009,AC:499.974,SAC:499.999,Avg:450.239,Dc:-0.045,Vin:239.09,Time:5.0084,BI1:0.00000,BI2:0.00000,ExtV:0.000000,ExtI:0.000,Tap:0.0000,0.100,Temps:24.10:26.90:27.60,Error:0,RA:1:1.22,OT:1,0.00,0.00,PMs:0.0,0.0,TS:0,0,0.000"
        self.idle_response = "NONE:IDLE ,MaxAC:0.000,AC:0.000,SAC:26.719,Avg:0.000,Dc:0.000,Vin:204.24,Time:0.0000,BI1:0.00000,BI2:0.00000,ExtV:0.040780,ExtI:0.000,Tap:0.0000,0.000,Temps:27.00:27.00:27.00,Error:0,RA:2:4.93,OT:3,0.00,0.00,PMs:17.9,34.9,TS:16085,0,0.000"
        self.qcfg_response = "Model:500,SerialNum:20507040009,HardwareRev:1.0000,FirmwareRev:1.745,BootLoaderRev:1.052,DSPRev:1.0000,CPLDRev:26,SCRRev:1,Cal?:1,CalDate:,Vin:480,CV:0,BV:1002,TMAX:90,90,90,"
        self.qsmpl_responses = [
            "0,Starting Apply,0.0000\n328,DflRms,4.9349",
            "568,OverCnt,117.0000\n568,OverVal,76.9250",
            "",
        ]

    def connect(self) -> None:
        self._sock = object()  # type: ignore[assignment]

    def close(self) -> None:
        self._sock = None

    def send_command(self, command: str, **kwargs):
        normalized = command if command.endswith(";") else f"{command};"
        self.commands.append(normalized)

        class Result:
            def __init__(self, response: str) -> None:
                self.response = response

        if normalized == ";":
            return Result(self.idle_response)
        if normalized == "QCFG;":
            return Result(self.qcfg_response)
        if normalized == "LineInputMode,240;":
            return Result("Success,240")
        if normalized == "QSmpl;":
            return Result(self.qsmpl_responses[0])
        if normalized == "QSmpl,next;":
            self.sample_log_index += 1
            idx = min(self.sample_log_index, len(self.qsmpl_responses) - 1)
            return Result(self.qsmpl_responses[idx])
        if normalized.startswith("QRECLOSE"):
            return Result(self.poll_responses.pop(0))
        return Result("")

    def _read_response(self, **kwargs):
        if self.pending_response:
            response = self.pending_response
            self.pending_response = ""
            return response
        return ""

    def _log_traffic(self, direction: str, payload: str) -> None:
        return

    def _apply_post_command_delay(self, params, *, sequence, index, command):
        normalized = command if command.endswith(";") else f"{command};"
        command_name = normalized[:-1].split(",", 1)[0]
        delay_s = 0.0
        if (
            params.post_output_clear_delay_s > 0
            and params.clear_before_apply
            and index == 2
            and len(sequence) > 2
            and normalized == "CLEAR;"
            and sequence[1].startswith("OTAP,")
        ):
            delay_s = max(delay_s, params.post_output_clear_delay_s)
        delay_s = max(
            delay_s,
            params.command_delays_s.get(normalized, 0.0),
            params.command_delays_s.get(command_name, 0.0),
        )
        if delay_s > 0:
            self.sleeps.append(delay_s)


class SocketWithLifecycle:
    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.shutdown_calls: list[int] = []
        self.closed = False

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def shutdown(self, how: int) -> None:
        self.shutdown_calls.append(how)

    def close(self) -> None:
        self.closed = True


class ClientTests(unittest.TestCase):
    def test_send_command_detects_busy_session_message(self) -> None:
        client = Spi500Client("127.0.0.1", logger=logging.getLogger("test"))
        client._sock = object()  # type: ignore[assignment]
        client._read_response = lambda **kwargs: "Rts-There is already a connection built."  # type: ignore[method-assign]
        client._log_traffic = lambda direction, payload: None  # type: ignore[method-assign]

        class FakeSocket:
            def sendall(self, data: bytes) -> None:
                return None

        client._sock = FakeSocket()  # type: ignore[assignment]
        with self.assertRaises(Spi500SessionBusyError):
            client.send_command(";")

    def test_read_response_tolerates_socket_timeout_between_chunks(self) -> None:
        # On Python <= 3.9 ``socket.timeout`` is a distinct OSError subclass, not an
        # alias of ``TimeoutError`` (aliased only from 3.10). A per-recv timeout must
        # keep the read loop polling; without catching socket.timeout the read aborts
        # with Spi500ConnectionError on 3.9.
        import socket

        client = Spi500Client("127.0.0.1", logger=logging.getLogger("test"))
        client._log_traffic = lambda direction, payload: None  # type: ignore[method-assign]

        class TimingOutSocket:
            def __init__(self) -> None:
                self._steps: list[Any] = [socket.timeout("timed out"), b"APPLYI:DONE;"]

            def recv(self, _size: int) -> bytes:
                step = self._steps.pop(0)
                if isinstance(step, BaseException):
                    raise step
                return cast(bytes, step)

        client._sock = TimingOutSocket()  # type: ignore[assignment]
        response = client._read_response(timeout=1.0)
        self.assertIn("APPLYI:DONE", response)

    def test_initialize_ethernet_session_matches_connection_log_sequence(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        result = client.initialize_ethernet_session(line_input_mode=240)
        idle_before = cast(Any, result["idle_before"])
        config = cast(Any, result["config"])
        idle_after = cast(Any, result["idle_after"])
        self.assertEqual(client.commands[:5], [";", "QCFG;", ";", "LineInputMode,240;", "su;"])
        self.assertEqual(idle_before.state, "IDLE")
        self.assertEqual(config.model, 500)
        self.assertEqual(idle_after.state, "IDLE")

    def test_initialize_ethernet_session_skip_startup_omits_su(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        result = client.initialize_ethernet_session(line_input_mode=240, send_startup=False)
        self.assertEqual(client.commands[:4], [";", "QCFG;", ";", "LineInputMode,240;"])
        self.assertNotIn("su;", client.commands)
        self.assertIsNone(result["startup"])

    def test_run_current_test_uses_reference_sequence_and_finishes_done(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)
        before_count = len(client.commands)
        with patch("spi500_client.client.time.sleep") as sleep_mock:
            result = client.run_current_test(
                CurrentTestParameters(
                    phase=1,
                    current=500,
                    duration_ms=5000,
                    tap=1,
                    output_channel=1,
                    max_current=575,
                    range_from_current=575.0,
                    wavedec=1,
                    feedback_mode="SAMPLE",
                    scrfa=50,
                    pwm=-1.0,
                    trips_to_lockout=1,
                    prok=0.2,
                    window=20,
                    step_percent=0,
                    reset_cycles=0,
                    post_startup_delay_s=0.75,
                ),
                poll_interval=0.0,
            )
        self.assertEqual(result.final_state, "DONE")
        self.assertTrue(result.success)
        self.assertEqual(result.t_real_s, 5.0084)
        self.assertEqual(result.timing_source, "QRY_TIME")
        self.assertEqual(result.current, 500)
        self.assertEqual(result.output_channel, 1)
        self.assertEqual(result.num_boosters, 0)
        test_commands = client.commands[before_count:]
        removed_selector_prefix = "SET" + "SWITCH" + "BOX"
        self.assertFalse(any(command.startswith(removed_selector_prefix) for command in test_commands))
        apply_command = "APPLYI,500,5000.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;"
        apply_index = test_commands.index(apply_command)
        self.assertEqual(test_commands[apply_index - 1], "SCRFA,50;")
        self.assertIn(0.5, client.sleeps)
        sleep_mock.assert_any_call(0.75)

    def test_run_current_test_collects_sample_log_when_enabled(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)

        result = client.run_current_test(
            CurrentTestParameters(
                phase=1,
                current=5,
                duration_ms=1000,
                tap=3,
                output_channel=3,
                collect_sample_log=True,
            ),
            poll_interval=0.0,
        )

        self.assertTrue(result.sample_log)
        self.assertEqual(result.sample_log[0].name, "Starting Apply")
        self.assertIn("DflRms", [event.name for event in result.sample_log])

    def test_run_current_test_can_preselect_output_before_program_sequence(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)
        before_count = len(client.commands)

        with patch("spi500_client.client.time.sleep") as sleep_mock:
            result = client.run_current_test(
                CurrentTestParameters(
                    phase=1,
                    current=50,
                    duration_ms=500,
                    tap=1,
                    output_channel=1,
                    tripmode="0,8,5",
                    max_current=57.5,
                    range_from_current=57.5,
                    collect_sample_log=True,
                    preselect_output_before_sequence=True,
                    post_output_select_delay_s=6.5,
                ),
                poll_interval=0.0,
            )

        self.assertTrue(result.success)
        test_commands = client.commands[before_count:]
        self.assertEqual(test_commands[0], "OTAP,1,0,P,0;")
        self.assertEqual(
            test_commands[:8],
            [
                "OTAP,1,0,P,0;",
                "CLEAR;",
                "OTAP,1,0,P,0;",
                "CLEAR;",
                "TRIPMODE,0,8,5;",
                "MAXI,57.5;",
                "RA,FromI,57.5;",
                "WAVEDEC,1;",
            ],
        )
        sleep_mock.assert_any_call(6.5)

    def test_run_current_test_streams_samples_through_callback(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)
        samples: list[Any] = []

        result = client.run_current_test(
            CurrentTestParameters(
                phase=1,
                current=5,
                duration_ms=1000,
                tap=3,
                output_channel=3,
            ),
            poll_interval=0.0,
            on_sample=samples.append,
        )

        self.assertTrue(result.success)
        self.assertEqual(samples[0].state, "DC_OFFSET")
        self.assertEqual(samples[-1].state, "DONE")
        self.assertGreaterEqual(len(samples), 2)
        self.assertEqual(samples[-1].ac, 499.974)
        self.assertEqual(samples[-1].sac, 499.999)
        self.assertEqual(result.history[-1].state, "DONE")

    def test_run_simple_current_test_can_initialize_and_reuse_current_flow(self) -> None:
        client = RecordingSpi500Client()
        client.connect()

        with patch("spi500_client.client.time.sleep") as sleep_mock:
            result = client.run_simple_current_test(
                phase=1,
                current=5,
                max_time_s=1.0,
                output_channel=3,
                initialize_ethernet=True,
                command_timeout=2.5,
                poll_interval=0.0,
                on_sample=lambda sample: None,
                parameter_overrides={"collect_sample_log": True},
            )

        self.assertTrue(result.success)
        self.assertEqual(result.final_state, "DONE")
        self.assertEqual(client.commands[:5], [";", "QCFG;", ";", "LineInputMode,240;", "su;"])
        first_test_command = client.commands[5]
        self.assertEqual(first_test_command, "OTAP,3,0,P,0;")
        sleep_mock.assert_any_call(0.2)
        self.assertIn("APPLYI,5,1000.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;", client.commands)

    def test_close_sends_best_effort_su_before_closing_socket(self) -> None:
        client = Spi500Client("127.0.0.1", logger=logging.getLogger("test"))
        sock = SocketWithLifecycle()
        client._sock = sock  # type: ignore[assignment]
        client._read_response = lambda **kwargs: ""  # type: ignore[method-assign]
        client._log_traffic = lambda direction, payload: None  # type: ignore[method-assign]

        with patch("spi500_client.client.time.sleep") as sleep_mock:
            client.close()

        self.assertEqual(sock.sent, [b"su;"])
        self.assertTrue(sock.shutdown_calls)
        self.assertTrue(sock.closed)
        sleep_mock.assert_called_once_with(client.DISCONNECT_SETTLE_DELAY_S)

    def test_run_current_test_attempts_recovery_from_initial_abort(self) -> None:
        client = RecordingSpi500Client()
        client.idle_response = client.idle_response.replace("NONE:IDLE", "NONE:ABORT")
        client.connect()

        client.run_current_test(
            CurrentTestParameters(
                phase=1,
                current=5,
                duration_ms=1000,
                tap=3,
                output_channel=3,
                booster_mode="S",
                tripmode="0,8,5",
                max_current=5.75,
                range_from_current=5.8,
                wavedec=1,
                recover_initial_abort=True,
                abort_recovery_delay_s=0.0,
                post_output_clear_delay_s=0.0,
            ),
            poll_interval=0.0,
        )

        self.assertEqual(client.commands[0], ";")
        self.assertIn("ABORT;", client.commands)

    def test_poll_timeout_during_active_state_is_retried(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)
        client.poll_responses = [
            "APPLYI,APPLY,NDX:0,msAtTime:149.0,msTotalTime:149.0,AC:499.047,SAC:500.00,ExtV:0.000000,ExtI:0.000,Tap:0.251,Vin:239.1,LI:0.04,MaxTemp:0.00,Temps:0.00:0.00:0.00,msTIMES:,Currents:",
            "APPLYI,DONE ,NDX:0,msAtTime:5008.4,msTotalTime:5120.0,AC:499.047,SAC:500.00,ExtV:0.000000,ExtI:0.000,Tap:0.000,Vin:239.1,LI:0.04,MaxTemp:0.00,Temps:0.00:0.00:0.00,msTIMES:,Currents:",
        ]
        client.pending_response = ""
        timeout_injected = False

        original_send_command = client.send_command

        def flaky_send(command: str, **kwargs):
            nonlocal timeout_injected
            normalized = command if command.endswith(";") else f"{command};"
            if (
                normalized == "QRECLOSE;"
                and not timeout_injected
                and len(client.poll_responses) == 1
            ):
                timeout_injected = True
                raise Spi500TimeoutError("No SPI500 response received within 2.00s.")
            return original_send_command(command, **kwargs)

        client.send_command = flaky_send  # type: ignore[method-assign]

        result = client.run_current_test(
            CurrentTestParameters(
                phase=1,
                current=500,
                duration_ms=5000,
                tap=1,
                output_channel=1,
                max_current=575,
                range_from_current=575.0,
                wavedec=1,
                feedback_mode="SAMPLE",
                scrfa=50,
                pwm=-1.0,
                trips_to_lockout=1,
                prok=0.2,
                window=20,
                step_percent=0,
                reset_cycles=0,
                post_startup_delay_s=0.0,
            ),
            poll_interval=0.0,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.final_state, "DONE")

    def test_abort_message_includes_interpreted_status_snapshot(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)
        client.poll_responses = [
            "APPLYI,WAIT ,NDX:0,msAtTime:23.4,msTotalTime:125.3,AC:0.014,SAC:0.00,ExtV:0.057516,ExtI:0.000,Tap:0.050,Vin:207.0,LI:0.04,MaxTemp:23.00,Temps:23.00:22.00:22.00,msTIMES:,Currents:",
            "APPLYI,ABORT,NDX:0,msAtTime:0.3,msTotalTime:28.8,AC:0.000,SAC:0.00,ExtV:0.061608,ExtI:0.000,Tap:0.000,Vin:206.0,LI:0.04,MaxTemp:23.00,Temps:23.00:22.00:22.00,msTIMES:,Currents:",
        ]
        client.pending_response = ""
        client.idle_response = (
            "APPLYI:ABORT,MaxAC:0.000,AC:0.000,SAC:13.382,Avg:0.000,Dc:0.000,Vin:206.69,"
            "Time:0.0003,BI1:0.00000,BI2:0.00000,ExtV:0.058029,ExtI:0.000,Tap:0.0000,0.050,"
            "Temps:23.00:22.00:22.00,Error:24,RA:3:0.50,OT:1,0.00,0.00,PMs:22.1,42.1,TS:407,0,0.000"
        )

        with self.assertRaises(Spi500AbortError) as ctx:
            client.run_current_test(
                CurrentTestParameters(
                    phase=1,
                    current=5,
                    duration_ms=500,
                    tap=1,
                    output_channel=1,
                    booster_mode="S",
                    max_current=5.75,
                    range_from_current=5.8,
                    wavedec=1,
                    feedback_mode="SAMPLE",
                    scrfa=50,
                    post_startup_delay_s=0.0,
                ),
                poll_interval=0.0,
            )

        self.assertIn("CURRENT_DETECTED_ON_OTHER_OUTPUT", str(ctx.exception))
        self.assertIn("output 3", str(ctx.exception))

    def test_preflight_check_blocks_apply_when_known_abort_is_present(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        client.initialize_ethernet_session(line_input_mode=240)
        client.idle_response = (
            "APPLYI:ABORT,MaxAC:0.000,AC:0.000,SAC:13.382,Avg:0.000,Dc:0.000,Vin:206.97,"
            "Time:0.0008,BI1:0.00000,BI2:0.00000,ExtV:0.051245,ExtI:0.000,Tap:0.0000,0.050,"
            "Temps:23.00:22.00:22.00,Error:22,RA:3:0.50,OT:3,0.00,0.00,PMs:18.3,42.1,TS:496,0,0.000"
        )
        before_count = len(client.commands)

        with self.assertRaises(Spi500AbortError) as ctx:
            client.run_current_test(
                CurrentTestParameters(
                    phase=1,
                    current=5,
                    duration_ms=500,
                    tap=3,
                    output_channel=3,
                    booster_mode="S",
                    max_current=5.75,
                    range_from_current=5.8,
                    wavedec=1,
                    feedback_mode="SAMPLE",
                    scrfa=50,
                    preflight_check_before_apply=True,
                    post_startup_delay_s=0.0,
                ),
                poll_interval=0.0,
            )

        test_commands = client.commands[before_count:]
        self.assertIn(";", test_commands)
        self.assertNotIn("APPLYI,5,500.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;", test_commands)
        self.assertIn("preflight check blocked APPLYI", str(ctx.exception))

    def test_curve_executor_generates_short_time_points_from_percent_window(self) -> None:
        executor = Spi500CurveTestExecutor(client=object())
        definition = Spi500CurveTestDefinition(
            output_channel=3,
            tap_current=10.0,
            min_current=9.5,
            max_current=10.5,
            start_percent=95.0,
            stop_percent=105.0,
            percent_increment=1.0,
            point_defaults={"phase": 1, "duration_ms": 726.0},
        )

        points = executor.build_points(definition)

        self.assertEqual(len(points), 11)
        self.assertEqual(points[0].current, 9.5)
        self.assertEqual(points[0].percent, 95.0)
        self.assertEqual(points[-1].current, 10.5)
        self.assertEqual(points[-1].percent, 105.0)

    def test_curve_executor_builds_single_applyi_program_from_curve_definition(self) -> None:
        executor = Spi500CurveTestExecutor(client=object())
        definition = Spi500CurveTestDefinition(
            output_channel=3,
            tap_current=10.0,
            min_current=9.5,
            max_current=10.5,
            start_percent=95.0,
            stop_percent=105.0,
            percent_increment=1.0,
            point_defaults={
                "phase": 1,
                "duration_ms": 726.0,
                "tap": 3,
                "num_boosters": 0,
                "booster_mode": "P",
                "full_sample_feedback": 0,
                "tripmode": "0,8,5",
                "range_from_current": 10.5,
                "wavedec": 10,
                "feedback_mode": "SAMPLE",
                "scrfa": 50,
                "pre_current": 0.0,
                "pre_duration_ms": 100.0,
                "pwm": -1.0,
                "trips_to_lockout": 1,
                "prok": 0.15,
                "apply_tap": 0,
                "start_phase": -1.0,
                "window": 10,
                "reset_cycles": 5,
            },
        )

        params = executor.build_curve_program_parameters(definition)

        self.assertEqual(params.current, 9.5)
        self.assertEqual(params.output_channel, 3)
        self.assertEqual(params.tap, 3)
        self.assertEqual(params.max_current, 10.5)
        self.assertEqual(params.range_from_current, 10.5)
        self.assertEqual(params.pre_duration_ms, 100.0)
        self.assertEqual(params.window, 10)
        self.assertEqual(params.step_percent, 1.0)
        self.assertEqual(params.reset_cycles, 5)

    def test_curve_executor_estimates_longer_timeout_for_short_time_resets(self) -> None:
        executor = Spi500CurveTestExecutor(client=object())
        params = CurrentTestParameters(
            phase=1,
            current=9.5,
            duration_ms=726.0,
            tap=3,
            output_channel=3,
            pre_duration_ms=100.0,
            reset_cycles=8,
            clear_before_apply=True,
            post_output_clear_delay_s=0.5,
        )

        timeout_s = executor.estimate_point_timeout(params)

        self.assertGreater(timeout_s, 6.0)

    def test_curve_executor_builds_log_reference_sequence_without_fixed_test_preflight_shape(self) -> None:
        executor = Spi500CurveTestExecutor(client=object())
        params = CurrentTestParameters(
            phase=1,
            current=9.025,
            duration_ms=726.0,
            tap=3,
            output_channel=3,
            num_boosters=0,
            booster_mode="P",
            full_sample_feedback=0,
            tripmode="0,8,5",
            max_current=9.975,
            range_from_current=10.4,
            wavedec=10,
            collect_sample_log=True,
            feedback_mode="SAMPLE",
            scrfa=50,
            pre_current=0.0,
            pre_duration_ms=100.0,
            pwm=-1.0,
            trips_to_lockout=1,
            prok=0.15,
            apply_tap=0,
            start_phase=-1.0,
            window=10,
            step_percent=2.0,
            reset_cycles=5,
        )

        sequence = executor.build_curve_program_sequence(params)

        self.assertEqual(
            sequence,
            [
                "OTAP,3,0,P,0;",
                "CLEAR;",
                "TRIPMODE,0,8,5;",
                "MAXI,9.975;",
                "RA,FromI,10.4;",
                "WAVEDEC,10;",
                "QSmpl;",
                "QSmpl,next;",
                "CLEAR;",
                "FEEDBACK,SAMPLE;",
                "SCRFA,50;",
                "APPLYI,9.025,726.000,0,100.000,-1.0000,1,0.150,0,-1.0,10,2,5;",
            ],
        )

    def test_run_curve_test_exposes_public_client_api_and_streams_samples(self) -> None:
        client = RecordingSpi500Client()
        client.connect()
        samples: list[Any] = []
        definition = Spi500CurveTestDefinition(
            output_channel=3,
            tap_current=9.5,
            min_current=9.025,
            max_current=9.975,
            start_percent=95.0,
            stop_percent=105.0,
            percent_increment=2.0,
            point_defaults={"phase": 1, "duration_ms": 726.0},
        )

        def fake_run(self, definition_arg, *, on_sample=None, test_timeout_override=None):
            sample = TestStateSample(
                state="APPLY",
                timestamp_monotonic=1.0,
                elapsed_s=0.15,
                ac=9.52,
                sac=9.5,
                raw="APPLYI,APPLY,...",
            )
            if callable(on_sample):
                on_sample(sample)
            return Spi500CurveTestResult(
                outcome="NO_TRIP",
                curve_code="NT",
                points=[
                    Spi500CurvePointResult(
                        point=self.build_points(definition_arg)[0],
                        device_final_state="DONE",
                        success=True,
                        measured_current_ac=9.52,
                        measured_current_sac=9.5,
                        last_raw_response="APPLYI,DONE",
                        history=[sample],
                    )
                ],
            )

        with patch.object(Spi500CurveTestExecutor, "run", fake_run):
            result = client.run_curve_test(
                definition,
                initialize_ethernet=True,
                line_input_mode=240,
                send_startup=False,
                test_timeout=12.0,
                on_sample=samples.append,
            )

        self.assertEqual(client.commands[:4], [";", "QCFG;", ";", "LineInputMode,240;"])
        self.assertNotIn("su;", client.commands[:5])
        self.assertEqual(result.outcome, "NO_TRIP")
        self.assertEqual(result.points[0].measured_current_sac, 9.5)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].sac, 9.5)


if __name__ == "__main__":
    unittest.main()
