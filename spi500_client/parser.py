from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple, Union

from .diagnostics import describe_error_code
from .exceptions import Spi500ParseError
from .models import SpiConfig, SpiRecloseStatus, SpiSampleEvent, SpiStatus


def clean_response(raw: str) -> str:
    text = raw.replace("\r", "")
    lines = [line.strip() for line in text.split("\n")]
    filtered = [line for line in lines if line and line != ";"]
    cleaned = "\n".join(filtered).strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
    return cleaned


def parse_qcfg(raw: str) -> SpiConfig:
    cleaned = clean_response(raw)
    fields = _parse_key_value_csv(cleaned)
    config = SpiConfig(
        raw=cleaned,
        model=_to_int(fields.pop("Model", None)),
        serial_number=fields.pop("SerialNum", None),
        hardware_rev=fields.pop("HardwareRev", None),
        firmware_rev=fields.pop("FirmwareRev", None),
        bootloader_rev=fields.pop("BootLoaderRev", None),
        dsp_rev=fields.pop("DSPRev", None),
        cpld_rev=fields.pop("CPLDRev", None),
        scr_rev=fields.pop("SCRRev", None),
        cal_required=_to_bool(fields.pop("Cal?", None)),
        cal_date=fields.pop("CalDate", None),
        vin=_to_float(fields.pop("Vin", None)),
        contactor_voltage=_to_float(fields.pop("CV", None)),
        build_rev=fields.pop("BV", None),
        max_temps=_split_numeric_sequence(fields.pop("TMAX", None), separator=","),
        extra_fields=fields,
    )
    return config


def parse_qry(raw: str) -> SpiStatus:
    cleaned = clean_response(raw)
    if not cleaned:
        raise Spi500ParseError("Empty QRY response.")
    header, remainder = _split_header_and_rest(cleaned)
    mode, state = _parse_mode_state_header(header)
    fields = _parse_key_value_csv(remainder)

    range_value, subrange = _parse_range(fields.pop("RA", None))
    otap, upper_non_zero, lower_non_zero = _parse_ot(fields.pop("OT", None))
    pms_avg_us, pms_worst_us = _parse_pair(fields.pop("PMs", None))
    ts_read_cycle_counter, ts_bad_adc_frame_counter, ts_ext_current = _parse_triplet(
        fields.pop("TS", None)
    )
    tap, latch_tap = _parse_tap_pair(fields.pop("Tap", None))
    error_code = _to_int(fields.pop("Error", None))
    error_name, error_detail = describe_error_code(error_code, otap=otap)

    return SpiStatus(
        raw=cleaned,
        mode=mode,
        state=state,
        max_ac=_to_float(fields.pop("MaxAC", None)),
        ac=_to_float(fields.pop("AC", None)),
        sac=_to_float(fields.pop("SAC", None)),
        average=_to_float(fields.pop("Avg", None)),
        dc=_to_float(fields.pop("Dc", None)),
        vin=_to_float(fields.pop("Vin", None)),
        time_s=_to_float(fields.pop("Time", None)),
        bi1=_to_float(fields.pop("BI1", None)),
        bi2=_to_float(fields.pop("BI2", None)),
        ext_v=_to_float(fields.pop("ExtV", None)),
        ext_i=_to_float(fields.pop("ExtI", None)),
        tap=tap,
        latch_tap=latch_tap,
        temps=_split_numeric_sequence(fields.pop("Temps", None)),
        error_code=error_code,
        error_name=error_name,
        error_detail=error_detail,
        range_value=range_value,
        subrange=subrange,
        otap=otap,
        upper_non_zero=upper_non_zero,
        lower_non_zero=lower_non_zero,
        pms_avg_us=pms_avg_us,
        pms_worst_us=pms_worst_us,
        ts_read_cycle_counter=ts_read_cycle_counter,
        ts_bad_adc_frame_counter=ts_bad_adc_frame_counter,
        ts_ext_current=ts_ext_current,
        extra_fields=fields,
    )


def parse_qreclose(raw: str) -> SpiRecloseStatus:
    cleaned = clean_response(raw)
    if not cleaned:
        raise Spi500ParseError("Empty QRECLOSE response.")
    mode, state, remainder = _split_reclose_header(cleaned)
    fields = _parse_key_value_csv(remainder)
    return SpiRecloseStatus(
        raw=cleaned,
        mode=mode,
        state=state,
        ndx=_to_int(fields.pop("NDX", None)),
        ms_at_time=_to_float(fields.pop("msAtTime", None)),
        ms_total_time=_to_float(fields.pop("msTotalTime", None)),
        ac=_to_float(fields.pop("AC", None)),
        sac=_to_float(fields.pop("SAC", None)),
        ext_v=_to_float(fields.pop("ExtV", None)),
        ext_i=_to_float(fields.pop("ExtI", None)),
        tap=_to_float(fields.pop("Tap", None)),
        vin=_to_float(fields.pop("Vin", None)),
        line_current=_to_float(fields.pop("LI", None)),
        max_temp=_to_float(fields.pop("MaxTemp", None)),
        temps=_split_numeric_sequence(fields.pop("Temps", None)),
        ms_times=_split_numeric_sequence(fields.pop("msTIMES", None), separator="|"),
        currents=_split_numeric_sequence(fields.pop("Currents", None), separator="|"),
        extra_fields=fields,
    )


def parse_status_response(raw: str) -> Union[SpiStatus, SpiRecloseStatus]:
    cleaned = clean_response(raw)
    if "NDX:" in cleaned and cleaned.startswith("APPLYI,"):
        return parse_qreclose(cleaned)
    return parse_qry(cleaned)


def infer_state(raw: str) -> Optional[str]:
    cleaned = clean_response(raw)
    if not cleaned:
        return None
    match = re.search(r"APPLYI[:,]\s*([A-Z_ ]+)", cleaned)
    if not match:
        return None
    state = _normalize_state(match.group(1))
    return state if state else None


def parse_qsmpl_log(raw: str) -> List[SpiSampleEvent]:
    cleaned = clean_response(raw)
    if not cleaned:
        return []

    events: List[SpiSampleEvent] = []
    for line in cleaned.splitlines():
        parts = [part.strip() for part in line.split(",", 2)]
        if len(parts) < 2:
            continue
        try:
            timestamp_ms = int(float(parts[0]))
        except ValueError:
            continue
        name = parts[1]
        raw_value = parts[2] if len(parts) > 2 else ""
        events.append(
            SpiSampleEvent(
                timestamp_ms=timestamp_ms,
                name=name,
                value=_to_float(raw_value),
                raw_value=raw_value,
            )
        )
    return events


def _split_header_and_rest(cleaned: str) -> Tuple[str, str]:
    if "," not in cleaned:
        return cleaned, ""
    first, rest = cleaned.split(",", 1)
    return first.strip(), rest.strip()


def _split_reclose_header(cleaned: str) -> Tuple[Optional[str], Optional[str], str]:
    parts = cleaned.split(",", 2)
    mode = parts[0].strip() if len(parts) > 0 else None
    state = _normalize_state(parts[1]) if len(parts) > 1 else None
    remainder = parts[2].strip() if len(parts) > 2 else ""
    return mode, state, remainder


def _parse_mode_state_header(
    header: str, delimiter: str = ":"
) -> Tuple[Optional[str], Optional[str]]:
    if delimiter in header:
        mode, state = header.split(delimiter, 1)
        return mode.strip() or None, _normalize_state(state)
    if "," in header:
        mode, state = header.split(",", 1)
        return mode.strip() or None, _normalize_state(state)
    return header.strip() or None, None


def _normalize_state(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    state = value.strip().rstrip(",;").strip().upper()
    return state if state else None


def _parse_key_value_csv(text: str) -> Dict[str, str]:
    if not text:
        return {}
    parts = [part.strip() for part in text.split(",")]
    result: Dict[str, str] = {}
    current_key: Optional[str] = None
    for part in parts:
        if not part:
            continue
        if ":" in part:
            key, value = part.split(":", 1)
            current_key = key.strip()
            result[current_key] = value.strip()
            continue
        if current_key is not None:
            result[current_key] = f"{result[current_key]},{part.strip()}".strip(",")
        else:
            result[part] = ""
    return result


def _parse_range(value: Optional[str]) -> Tuple[Optional[int], Optional[float]]:
    if not value:
        return None, None
    parts = [item.strip() for item in value.split(":") if item.strip()]
    return _to_int(parts[0]) if parts else None, _to_float(parts[1]) if len(parts) > 1 else None


def _parse_ot(
    value: Optional[str],
) -> Tuple[Optional[int], Optional[float], Optional[float]]:
    if not value:
        return None, None, None
    parts = [item.strip() for item in value.split(",")]
    return (
        _to_int(parts[0]) if len(parts) > 0 else None,
        _to_float(parts[1]) if len(parts) > 1 else None,
        _to_float(parts[2]) if len(parts) > 2 else None,
    )


def _parse_pair(value: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    if not value:
        return None, None
    parts = [item.strip() for item in value.split(",")]
    return _to_float(parts[0]) if parts else None, _to_float(parts[1]) if len(parts) > 1 else None


def _parse_triplet(
    value: Optional[str],
) -> Tuple[Optional[int], Optional[int], Optional[float]]:
    if not value:
        return None, None, None
    parts = [item.strip() for item in value.split(",")]
    return (
        _to_int(parts[0]) if len(parts) > 0 else None,
        _to_int(parts[1]) if len(parts) > 1 else None,
        _to_float(parts[2]) if len(parts) > 2 else None,
    )


def _parse_tap_pair(value: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    if not value:
        return None, None
    parts = [item.strip() for item in value.split(",")]
    return _to_float(parts[0]) if parts else None, _to_float(parts[1]) if len(parts) > 1 else None


def _split_numeric_sequence(value: Optional[str], separator: str = ":") -> List[float]:
    if not value:
        return []
    if separator == ",":
        items = [item.strip() for item in value.split(",")]
    else:
        items = [item.strip() for item in value.split(separator)]
    numbers: List[float] = []
    for item in items:
        numeric = _to_float(item)
        if numeric is not None:
            numbers.append(numeric)
    return numbers


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _to_int(value: Any) -> Optional[int]:
    numeric = _to_float(value)
    if numeric is None:
        return None
    return int(numeric)


def _to_bool(value: Any) -> Optional[bool]:
    numeric = _to_int(value)
    if numeric is None:
        return None
    return bool(numeric)
