from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .exceptions import Spi500ParseError, Spi500TimeoutError
from .models import SpiRecloseStatus, SpiSampleEvent, SpiStatus, TestStateSample
from .parser import clean_response, infer_state, parse_status_response
from .protocol import (
    DEFAULT_TEST_TIMEOUT_MARGIN_S,
    TERMINAL_STATES,
    CurrentTestParameters,
    build_applyi_command,
    build_feedback_command,
    build_maxi_command,
    build_output_select_command,
    build_ra_command,
    build_ra_from_i_command,
    build_scrfa_command,
    build_tripmode_command,
    build_wavedec_command,
    canonical_command_name,
)


@dataclass
class Spi500CurvePointDefinition:
    index: int
    current: float
    percent: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Spi500CurveTestDefinition:
    output_channel: int
    tap_current: float
    min_current: float
    max_current: float
    start_percent: float
    stop_percent: float
    percent_increment: float
    point_defaults: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Spi500CurvePointResult:
    point: Spi500CurvePointDefinition
    device_final_state: str
    success: bool
    measured_current_ac: Optional[float] = None
    measured_current_sac: Optional[float] = None
    last_raw_response: str = ""
    history: List[TestStateSample] = field(default_factory=list)
    sample_log: List[SpiSampleEvent] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "point": self.point.to_dict(),
            "device_final_state": self.device_final_state,
            "success": self.success,
            "measured_current_ac": self.measured_current_ac,
            "measured_current_sac": self.measured_current_sac,
            "last_raw_response": self.last_raw_response,
            "history": [sample.to_dict() for sample in self.history],
            "sample_log": [event.to_dict() for event in self.sample_log],
            "notes": list(self.notes),
        }


@dataclass
class Spi500CurveTestResult:
    outcome: str
    curve_code: Optional[str] = None
    points: List[Spi500CurvePointResult] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "outcome": self.outcome,
            "curve_code": self.curve_code,
            "points": [point.to_dict() for point in self.points],
            "notes": list(self.notes),
        }


class Spi500CurveTestExecutor:
    def __init__(self, client: Any) -> None:
        self.client = client

    def build_points(
        self,
        definition: Spi500CurveTestDefinition,
    ) -> List[Spi500CurvePointDefinition]:
        points: List[Spi500CurvePointDefinition] = []
        percent = definition.start_percent
        index = 1
        max_iterations = 1000
        while percent <= definition.stop_percent + 1e-9:
            current = round((definition.tap_current * percent) / 100.0, 6)
            if definition.min_current - 1e-9 <= current <= definition.max_current + 1e-9:
                points.append(
                    Spi500CurvePointDefinition(
                        index=index,
                        current=current,
                        percent=round(percent, 6),
                    )
                )
                index += 1
            percent = round(percent + definition.percent_increment, 6)
            max_iterations -= 1
            if max_iterations <= 0:
                raise ValueError("Curve point generation exceeded safe iteration limit.")
        if not points:
            raise ValueError("Curve definition did not generate any points.")
        return points

    def build_point_parameters(
        self,
        definition: Spi500CurveTestDefinition,
        point: Spi500CurvePointDefinition,
    ) -> CurrentTestParameters:
        payload = dict(definition.point_defaults)
        payload.setdefault("phase", 1)
        payload["current"] = point.current
        payload["output_channel"] = definition.output_channel
        payload.setdefault("tap", definition.output_channel)
        payload.setdefault("max_current", definition.max_current)
        if "range_from_current" not in payload and "range_value" not in payload:
            payload["range_from_current"] = definition.max_current
        return CurrentTestParameters(**payload)

    def build_curve_program_parameters(
        self,
        definition: Spi500CurveTestDefinition,
    ) -> CurrentTestParameters:
        start_current = max(
            definition.min_current,
            round((definition.tap_current * definition.start_percent) / 100.0, 6),
        )
        stop_current = min(
            definition.max_current,
            round((definition.tap_current * definition.stop_percent) / 100.0, 6),
        )
        if stop_current < start_current:
            raise ValueError("Curve stop current must be greater than or equal to start current.")

        payload = dict(definition.point_defaults)
        payload.setdefault("phase", 1)
        payload["current"] = start_current
        payload["output_channel"] = definition.output_channel
        payload.setdefault("tap", definition.output_channel)
        payload["step_percent"] = definition.percent_increment
        payload.setdefault("max_current", stop_current)
        if "range_from_current" not in payload and "range_value" not in payload:
            payload["range_from_current"] = stop_current
        return CurrentTestParameters(**payload)

    def build_curve_program_sequence(self, params: CurrentTestParameters) -> List[str]:
        selected_output = params.output_channel if params.output_channel is not None else params.tap
        commands = [
            build_output_select_command(
                output_channel=selected_output,
                num_boosters=params.num_boosters,
                booster_mode=params.booster_mode,
                full_sample_feedback=params.full_sample_feedback,
            ),
        ]
        if params.clear_before_apply:
            commands.append("CLEAR;")
        if params.tripmode:
            commands.append(build_tripmode_command(params.tripmode))
        if params.max_current is not None:
            commands.append(build_maxi_command(params.max_current))
        if params.range_from_current is not None:
            commands.append(build_ra_from_i_command(params.range_from_current))
        elif params.range_value is not None:
            commands.append(build_ra_command(params.range_value))
        if params.wavedec is not None:
            commands.append(build_wavedec_command(params.wavedec))
        if params.collect_sample_log:
            commands.extend(["QSmpl;", "QSmpl,next;"])
        if params.clear_before_apply:
            commands.append("CLEAR;")
        if params.feedback_mode:
            commands.append(build_feedback_command(params.feedback_mode))
        commands.append(build_scrfa_command(params.scrfa))
        commands.append(
            build_applyi_command(
                current=params.current,
                duration_ms=params.duration_ms,
                pre_current=params.pre_current,
                pre_duration_ms=params.pre_duration_ms,
                pwm=params.pwm,
                trips_to_lockout=params.trips_to_lockout,
                prok=params.prok,
                tap=params.apply_tap,
                start_phase=params.start_phase,
                window=params.window,
                step_percent=params.step_percent,
                reset_cycles=params.reset_cycles,
            )
        )
        return commands

    def estimate_point_timeout(self, params: CurrentTestParameters) -> float:
        reset_cycles = max(0, params.reset_cycles or 0)
        reset_multiplier = 1.0 + (0.5 * float(reset_cycles))
        runtime_s = (params.pre_duration_ms + params.duration_ms) / 1000.0
        runtime_s *= reset_multiplier
        runtime_s += params.post_startup_delay_s
        runtime_s += params.post_output_clear_delay_s if params.clear_before_apply else 0.0
        return runtime_s + DEFAULT_TEST_TIMEOUT_MARGIN_S

    def run(
        self,
        definition: Spi500CurveTestDefinition,
        *,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
        test_timeout_override: Optional[float] = None,
    ) -> Spi500CurveTestResult:
        params = self.build_curve_program_parameters(definition)
        point = Spi500CurvePointDefinition(
            index=1,
            current=params.current,
            percent=round((params.current / definition.tap_current) * 100.0, 6),
        )
        result = self._run_point(
            point,
            params,
            on_sample=on_sample,
            test_timeout_override=test_timeout_override,
        )
        results = [result]

        explicit_trip = result.device_final_state == "TRIP"
        if explicit_trip:
            outcome = "TRIP"
            curve_code = "TRIP"
        else:
            outcome = "NO_TRIP"
            curve_code = "NT"

        return Spi500CurveTestResult(
            outcome=outcome,
            curve_code=curve_code,
            points=results,
            notes=[],
        )

    def _build_point_result(
        self,
        *,
        point: Spi500CurvePointDefinition,
        params: CurrentTestParameters,
        state: str,
        last_status: Optional[Any],
        last_raw_response: str,
        history: List[TestStateSample],
    ) -> Spi500CurvePointResult:
        sample_log = self.client._collect_sample_log() if params.collect_sample_log else []
        return Spi500CurvePointResult(
            point=point,
            device_final_state=state,
            success=state in {"DONE", "TRIP", "ABORT"},
            measured_current_ac=getattr(last_status, "ac", None),
            measured_current_sac=getattr(last_status, "sac", None),
            last_raw_response=clean_response(last_raw_response),
            history=history,
            sample_log=sample_log,
            notes=self._point_notes(params),
        )

    def _run_point(
        self,
        point: Spi500CurvePointDefinition,
        params: CurrentTestParameters,
        *,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
        test_timeout_override: Optional[float] = None,
    ) -> Spi500CurvePointResult:
        effective_command_timeout = self.client.command_timeout
        effective_poll_interval = self.client.poll_interval
        effective_test_timeout = (
            test_timeout_override
            if test_timeout_override is not None
            else self.estimate_point_timeout(params)
        )

        self.client._prepare_test_start(params, timeout=effective_command_timeout)
        if params.post_startup_delay_s > 0:
            time.sleep(params.post_startup_delay_s)

        sequence = self.build_curve_program_sequence(params)
        setup_commands = sequence[:-1]
        apply_command = sequence[-1]
        for index, command in enumerate(setup_commands):
            command_name = canonical_command_name(command)
            expects_response = command_name in {"QSmpl", "QReclose", "QRY", "QCFG"}
            self.client.send_command(
                command,
                expect_response=expects_response,
                timeout=effective_command_timeout,
            )
            self.client._apply_post_command_delay(
                params, sequence=sequence, index=index, command=command
            )
        self.client.send_command(
            apply_command,
            expect_response=False,
            timeout=effective_command_timeout,
        )
        return self._poll_point_until_complete(
            point,
            params,
            effective_test_timeout,
            effective_poll_interval,
            on_sample=on_sample,
        )

    def _poll_point_until_complete(
        self,
        point: Spi500CurvePointDefinition,
        params: CurrentTestParameters,
        timeout: float,
        poll_interval: float,
        *,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
    ) -> Spi500CurvePointResult:
        started = time.monotonic()
        history: List[TestStateSample] = []
        last_status: Optional[Any] = None
        last_raw_response = ""

        while True:
            loop_started = time.monotonic()
            if time.monotonic() - started > timeout:
                raise Spi500TimeoutError(
                    f"Timed out waiting for curve point {point.index} after {timeout:.2f}s."
                )

            result = self.client.send_command(
                "QRECLOSE",
                timeout=max(self.client.command_timeout, poll_interval + 0.2),
            )
            raw = result.response
            last_raw_response = raw
            status, state = self._parse_point_status(raw)
            if status is not None:
                last_status = status
            if state is not None:
                sample = self._make_sample(state, status, raw)
                history.append(sample)
                if callable(on_sample):
                    on_sample(sample)
                if state in TERMINAL_STATES:
                    return self._build_point_result(
                        point=point,
                        params=params,
                        state=state,
                        last_status=last_status,
                        last_raw_response=last_raw_response,
                        history=history,
                    )

            try:
                pending = self.client._read_response(
                    timeout=poll_interval,
                    idle_gap=self.client.read_idle_gap,
                    expected_pattern=None,
                    allow_empty=True,
                )
            except Spi500TimeoutError:
                pending = ""

            if pending:
                last_raw_response = pending
                status, state = self._parse_point_status(pending)
                if status is not None:
                    last_status = status
                if state is not None:
                    sample = self._make_sample(state, status, pending)
                    history.append(sample)
                    if callable(on_sample):
                        on_sample(sample)
                    if state in TERMINAL_STATES:
                        return self._build_point_result(
                            point=point,
                            params=params,
                            state=state,
                            last_status=last_status,
                            last_raw_response=last_raw_response,
                            history=history,
                        )

            remaining_sleep = poll_interval - (time.monotonic() - loop_started)
            if remaining_sleep > 0:
                time.sleep(remaining_sleep)

    def _parse_point_status(self, raw: str) -> tuple[Optional[Any], Optional[str]]:
        try:
            parsed = parse_status_response(raw)
        except Spi500ParseError:
            return None, infer_state(raw)
        return parsed, parsed.state

    def _make_sample(
        self,
        state: str,
        status: Optional[Any],
        raw: str,
    ) -> TestStateSample:
        elapsed_s: Optional[float] = None
        if isinstance(status, SpiRecloseStatus):
            elapsed_s = status.ms_total_time / 1000.0 if status.ms_total_time is not None else None
        elif isinstance(status, SpiStatus):
            elapsed_s = status.time_s
        return TestStateSample(
            state=state,
            timestamp_monotonic=time.monotonic(),
            elapsed_s=elapsed_s,
            ac=getattr(status, "ac", None),
            sac=getattr(status, "sac", None),
            raw=clean_response(raw),
        )

    def _point_notes(self, params: CurrentTestParameters) -> List[str]:
        return [
            f"Window={params.window}, Step={params.step_percent}, Reset={params.reset_cycles}.",
        ]
