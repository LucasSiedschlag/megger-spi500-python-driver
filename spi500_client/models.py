from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Union


@dataclass
class CommandResult:
    command: str
    response: str
    started_at: datetime
    completed_at: datetime
    duration_s: float

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["started_at"] = self.started_at.isoformat()
        data["completed_at"] = self.completed_at.isoformat()
        return data


@dataclass
class SpiConfig:
    raw: str
    model: Optional[int] = None
    serial_number: Optional[str] = None
    hardware_rev: Optional[str] = None
    firmware_rev: Optional[str] = None
    bootloader_rev: Optional[str] = None
    dsp_rev: Optional[str] = None
    cpld_rev: Optional[str] = None
    scr_rev: Optional[str] = None
    cal_required: Optional[bool] = None
    cal_date: Optional[str] = None
    vin: Optional[float] = None
    contactor_voltage: Optional[float] = None
    build_rev: Optional[str] = None
    max_temps: List[float] = field(default_factory=list)
    extra_fields: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SpiStatus:
    raw: str
    mode: Optional[str] = None
    state: Optional[str] = None
    max_ac: Optional[float] = None
    ac: Optional[float] = None
    sac: Optional[float] = None
    average: Optional[float] = None
    dc: Optional[float] = None
    vin: Optional[float] = None
    time_s: Optional[float] = None
    bi1: Optional[float] = None
    bi2: Optional[float] = None
    ext_v: Optional[float] = None
    ext_i: Optional[float] = None
    tap: Optional[float] = None
    latch_tap: Optional[float] = None
    temps: List[float] = field(default_factory=list)
    error_code: Optional[int] = None
    error_name: Optional[str] = None
    error_detail: Optional[str] = None
    range_value: Optional[int] = None
    subrange: Optional[float] = None
    otap: Optional[int] = None
    upper_non_zero: Optional[float] = None
    lower_non_zero: Optional[float] = None
    pms_avg_us: Optional[float] = None
    pms_worst_us: Optional[float] = None
    ts_read_cycle_counter: Optional[int] = None
    ts_bad_adc_frame_counter: Optional[int] = None
    ts_ext_current: Optional[float] = None
    extra_fields: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SpiRecloseStatus:
    raw: str
    mode: Optional[str] = None
    state: Optional[str] = None
    ndx: Optional[int] = None
    ms_at_time: Optional[float] = None
    ms_total_time: Optional[float] = None
    ac: Optional[float] = None
    sac: Optional[float] = None
    ext_v: Optional[float] = None
    ext_i: Optional[float] = None
    tap: Optional[float] = None
    vin: Optional[float] = None
    line_current: Optional[float] = None
    max_temp: Optional[float] = None
    temps: List[float] = field(default_factory=list)
    ms_times: List[float] = field(default_factory=list)
    currents: List[float] = field(default_factory=list)
    extra_fields: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TestStateSample:
    state: str
    timestamp_monotonic: float
    elapsed_s: Optional[float] = None
    ac: Optional[float] = None
    sac: Optional[float] = None
    raw: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SpiSampleEvent:
    timestamp_ms: int
    name: str
    value: Optional[float] = None
    raw_value: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TestResult:
    success: bool
    final_state: str
    total_time_s: Optional[float] = None
    t_real_s: Optional[float] = None
    timing_source: Optional[str] = None
    measured_current_ac: Optional[float] = None
    measured_current_sac: Optional[float] = None
    current: Optional[float] = None
    output_channel: Optional[int] = None
    num_boosters: Optional[int] = None
    last_raw_response: str = ""
    history: List[TestStateSample] = field(default_factory=list)
    sample_log: List[SpiSampleEvent] = field(default_factory=list)
    final_status: Optional[Union[SpiStatus, SpiRecloseStatus]] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        if self.final_status is not None:
            data["final_status"] = self.final_status.to_dict()
        return data
