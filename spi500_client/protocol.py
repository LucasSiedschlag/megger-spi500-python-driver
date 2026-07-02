from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union

DEFAULT_PORT = 8000
DEFAULT_CONNECT_TIMEOUT = 3.0
DEFAULT_COMMAND_TIMEOUT = 2.0
DEFAULT_TEST_TIMEOUT_MARGIN_S = 3.0
DEFAULT_POLL_INTERVAL_S = 0.05
DEFAULT_READ_IDLE_GAP_S = 0.05
DEFAULT_SOCKET_CHUNK_SIZE = 4096
DEFAULT_POST_STARTUP_DELAY_S = 0.2
DEFAULT_POST_OUTPUT_SELECT_DELAY_S = 0.0

TERMINAL_STATES = {"TRIP", "DONE", "ABORT", "IDLE"}
NON_TERMINAL_STATES = {"START", "WAIT", "APPLY", "DC_OFFSET"}
KNOWN_STATES = TERMINAL_STATES | NON_TERMINAL_STATES


@dataclass
class CurrentTestParameters:
    phase: int
    current: float
    duration_ms: float
    tap: int = 1
    output_channel: Optional[int] = None
    num_boosters: int = 0
    booster_mode: str = "P"
    full_sample_feedback: int = 0
    tripmode: Optional[str] = None
    max_current: Optional[float] = None
    range_value: Optional[int] = None
    range_from_current: Optional[float] = None
    wavedec: Optional[int] = 1
    feedback_mode: Optional[str] = "SAMPLE"
    scrfa: int = 50
    pre_current: float = 0.0
    pre_duration_ms: float = 0.0
    pwm: float = -1.0
    trips_to_lockout: int = 1
    prok: float = 0.2
    apply_tap: int = 0
    start_phase: float = -1.0
    window: int = 20
    step_percent: Optional[float] = 0.0
    reset_cycles: Optional[int] = 0
    clear_before_apply: bool = True
    collect_sample_log: bool = False
    recover_initial_abort: bool = True
    preflight_check_before_apply: bool = False
    preselect_output_before_sequence: bool = False
    abort_recovery_delay_s: float = 0.2
    post_startup_delay_s: float = 0.0
    post_output_select_delay_s: float = 0.0
    post_output_clear_delay_s: float = 0.5
    command_delays_s: Dict[str, float] = field(default_factory=dict)


def normalize_command(command: str) -> str:
    normalized = command.strip()
    if not normalized:
        return ";"
    if not normalized.endswith(";"):
        normalized = f"{normalized};"
    return normalized


def canonical_command_name(command: str) -> str:
    head = normalize_command(command)[:-1].split(",", 1)[0].strip().upper()
    return {"QRECLOSE": "QReclose", "QSMPL": "QSmpl", "WAVDEC": "WAVEDEC"}.get(head, head)


def build_clear_command() -> str:
    return "CLEAR;"


def build_abort_command() -> str:
    return "ABORT;"


def build_tripmode_command(arguments: str) -> str:
    return normalize_command(f"TRIPMODE,{arguments}")


def build_otap_command(
    tap: int,
    num_boosters: int = 0,
    booster_mode: str = "P",
    full_sample_feedback: Optional[int] = None,
) -> str:
    parts = [f"OTAP,{tap},{num_boosters},{booster_mode.upper()}"]
    if full_sample_feedback is not None:
        parts.append(str(full_sample_feedback))
    return normalize_command(",".join(parts))


def build_output_select_command(
    output_channel: int,
    num_boosters: int = 0,
    booster_mode: str = "P",
    full_sample_feedback: Optional[int] = None,
) -> str:
    return build_otap_command(
        tap=output_channel,
        num_boosters=num_boosters,
        booster_mode=booster_mode,
        full_sample_feedback=full_sample_feedback,
    )


def build_maxi_command(max_current: float) -> str:
    return normalize_command(f"MAXI,{_format_number(max_current)}")


def build_ra_command(range_value: int) -> str:
    return normalize_command(f"RA,{range_value}")


def build_ra_from_i_command(current: float) -> str:
    return normalize_command(f"RA,FromI,{_format_number(current)}")


def build_wavedec_command(decimation: int) -> str:
    return normalize_command(f"WAVEDEC,{decimation}")


def build_scrfa_command(angle: Union[int, float]) -> str:
    return normalize_command(f"SCRFA,{_format_number(angle)}")


def build_feedback_command(mode: str) -> str:
    return normalize_command(f"FEEDBACK,{mode}")


def build_applyi_command(
    current: float,
    duration_ms: float,
    pre_current: float = 0.0,
    pre_duration_ms: float = 0.0,
    pwm: float = -1.0,
    trips_to_lockout: int = 1,
    prok: float = 0.2,
    tap: int = 0,
    start_phase: float = -1.0,
    window: int = 20,
    step_percent: Optional[float] = 0.0,
    reset_cycles: Optional[int] = 0,
) -> str:
    parts = [
        "APPLYI",
        _format_number(current),
        f"{duration_ms:.3f}",
        _format_number(pre_current),
        f"{pre_duration_ms:.3f}",
        f"{pwm:.4f}",
        str(trips_to_lockout),
        f"{prok:.3f}",
        str(tap),
        f"{start_phase:.1f}",
        str(window),
    ]
    if step_percent is not None:
        parts.append(_format_number(step_percent))
    if reset_cycles is not None:
        parts.append(str(reset_cycles))
    return normalize_command(",".join(parts))


def build_current_test_sequence(params: CurrentTestParameters) -> List[str]:
    selected_output = params.output_channel if params.output_channel is not None else params.tap
    commands = [
        build_clear_command(),
        build_output_select_command(
            output_channel=selected_output,
            num_boosters=params.num_boosters,
            booster_mode=params.booster_mode,
            full_sample_feedback=params.full_sample_feedback,
        ),
    ]
    if params.clear_before_apply:
        commands.append(build_clear_command())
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
        commands.append(build_clear_command())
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


def _format_number(value: Union[float, int]) -> str:
    if isinstance(value, int):
        return str(value)
    text = f"{value:.4f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
