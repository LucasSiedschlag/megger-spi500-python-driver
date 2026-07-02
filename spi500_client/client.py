from __future__ import annotations

import json
import logging
import socket
import time
from contextlib import suppress
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Union

from .curve import Spi500CurveTestDefinition, Spi500CurveTestExecutor, Spi500CurveTestResult
from .exceptions import (
    Spi500AbortError,
    Spi500ConnectionError,
    Spi500Error,
    Spi500ParseError,
    Spi500ProtocolError,
    Spi500SessionBusyError,
    Spi500TimeoutError,
)
from .models import (
    CommandResult,
    SpiConfig,
    SpiRecloseStatus,
    SpiSampleEvent,
    SpiStatus,
    TestResult,
    TestStateSample,
)
from .parser import (
    clean_response,
    infer_state,
    parse_qcfg,
    parse_qreclose,
    parse_qry,
    parse_qsmpl_log,
    parse_status_response,
)
from .protocol import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_POLL_INTERVAL_S,
    DEFAULT_PORT,
    DEFAULT_POST_OUTPUT_SELECT_DELAY_S,
    DEFAULT_POST_STARTUP_DELAY_S,
    DEFAULT_READ_IDLE_GAP_S,
    DEFAULT_SOCKET_CHUNK_SIZE,
    DEFAULT_TEST_TIMEOUT_MARGIN_S,
    TERMINAL_STATES,
    CurrentTestParameters,
    build_abort_command,
    build_current_test_sequence,
    build_output_select_command,
    canonical_command_name,
    normalize_command,
)


class Spi500Client:
    SESSION_BUSY_MARKER = "there is already a connection built"
    DISCONNECT_SETTLE_DELAY_S = 0.1

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        *,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        command_timeout: float = DEFAULT_COMMAND_TIMEOUT,
        read_idle_gap: float = DEFAULT_READ_IDLE_GAP_S,
        poll_interval: float = DEFAULT_POLL_INTERVAL_S,
        logger: Optional[logging.Logger] = None,
        session_log_path: Optional[str] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.connect_timeout = connect_timeout
        self.command_timeout = command_timeout
        self.read_idle_gap = read_idle_gap
        self.poll_interval = poll_interval
        self.logger = logger or logging.getLogger("spi500")
        self.session_log_path = session_log_path
        self._sock: Optional[socket.socket] = None
        self._cached_status: Optional[SpiStatus] = None
        self._cached_status_at: Optional[float] = None

    def connect(self) -> None:
        if self._sock is not None:
            return
        try:
            sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
            sock.settimeout(min(self.command_timeout, 0.25))
        except OSError as exc:
            raise Spi500ConnectionError(
                f"Could not connect to SPI500 at {self.host}:{self.port}: {exc}"
            ) from exc
        self._sock = sock
        self.logger.info("Connected to %s:%s", self.host, self.port)

    def close(self) -> None:
        sock, self._sock = self._sock, None
        if sock is None:
            return
        try:
            self._terminate_socket(sock)
        except (Spi500Error, OSError) as exc:
            self.logger.debug("SPI500 socket pre-close termination skipped: %s", exc)
        with suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)
        with suppress(OSError):
            sock.close()
        self.logger.info("Disconnected from %s:%s", self.host, self.port)

    def __enter__(self) -> Spi500Client:
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def send_command(
        self,
        command: str,
        *,
        expect_response: bool = True,
        expected_pattern: Optional[str] = None,
        timeout: Optional[float] = None,
        idle_gap: Optional[float] = None,
    ) -> CommandResult:
        self._ensure_connected()
        assert self._sock is not None
        normalized = normalize_command(command)
        started = datetime.now()
        started_monotonic = time.monotonic()
        encoded = normalized.encode("ascii")
        try:
            self._sock.sendall(encoded)
        except OSError as exc:
            raise Spi500ConnectionError(f"Failed to send command {normalized!r}: {exc}") from exc
        self._log_traffic("TX", normalized.rstrip())

        response = ""
        if expect_response or expected_pattern:
            response = self._read_response(
                timeout=timeout, idle_gap=idle_gap, expected_pattern=expected_pattern
            )
            cleaned_response = clean_response(response)
            if self.SESSION_BUSY_MARKER in cleaned_response.lower():
                raise Spi500SessionBusyError(
                    "SPI500 reported that another TCP session is already active. "
                    "Close the other client or power-cycle the Ethernet session before retrying."
                )
            if expected_pattern and expected_pattern not in cleaned_response:
                raise Spi500ProtocolError(
                    f"Expected pattern {expected_pattern!r} not found in "
                    f"response to {normalized!r}: {response!r}"
                )

        completed = datetime.now()
        return CommandResult(
            command=normalized,
            response=response,
            started_at=started,
            completed_at=completed,
            duration_s=time.monotonic() - started_monotonic,
        )

    def qcfg(self, *, timeout: Optional[float] = None) -> SpiConfig:
        return parse_qcfg(self.send_command("QCFG", timeout=timeout).response)

    def qry(self, *, timeout: Optional[float] = None) -> SpiStatus:
        return parse_qry(self.send_command("QRY", timeout=timeout).response)

    def qreclose(self, *, timeout: Optional[float] = None) -> SpiRecloseStatus:
        return parse_qreclose(self.send_command("QRECLOSE", timeout=timeout).response)

    def query_idle_status(self, *, timeout: Optional[float] = None) -> SpiStatus:
        status = parse_qry(self.send_command(";", timeout=timeout).response)
        self._cache_status(status)
        return status

    def set_line_input_mode(self, mode: int, *, timeout: Optional[float] = None) -> CommandResult:
        return self.send_command(
            f"LineInputMode,{mode}",
            timeout=timeout,
            expected_pattern=f"Success,{mode}",
        )

    def initialize_ethernet_session(
        self,
        *,
        line_input_mode: int = 240,
        timeout: Optional[float] = None,
        send_startup: bool = True,
    ) -> Dict[str, object]:
        effective_timeout = timeout if timeout is not None else self.command_timeout
        idle_before = self.query_idle_status(timeout=effective_timeout)
        config = self.qcfg(timeout=effective_timeout)
        idle_after = self.query_idle_status(timeout=effective_timeout)
        line_input = self.set_line_input_mode(line_input_mode, timeout=effective_timeout)
        startup: Optional[object] = None
        if send_startup:
            startup = self.send_command("su", expect_response=False, timeout=effective_timeout)
        self._cache_status(idle_after)
        return {
            "idle_before": idle_before,
            "config": config,
            "idle_after": idle_after,
            "line_input": line_input,
            "startup": startup,
        }

    def abort(self, *, timeout: Optional[float] = None) -> CommandResult:
        return self.send_command(build_abort_command(), expect_response=False, timeout=timeout)

    def run_simple_current_test(
        self,
        *,
        phase: int,
        current: float,
        max_time_s: float,
        output_channel: int,
        initialize_ethernet: bool = True,
        line_input_mode: int = 240,
        command_timeout: Optional[float] = None,
        poll_interval: Optional[float] = None,
        test_timeout: Optional[float] = None,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
        parameter_overrides: Optional[Dict[str, Any]] = None,
    ) -> TestResult:
        params_payload = dict(parameter_overrides or {})
        params_payload.setdefault("phase", phase)
        params_payload.setdefault("current", current)
        params_payload.setdefault("duration_ms", max_time_s * 1000.0)
        params_payload.setdefault("output_channel", output_channel)
        params_payload.setdefault("tap", output_channel)
        params_payload.setdefault("preselect_output_before_sequence", True)
        params_payload.setdefault("post_startup_delay_s", DEFAULT_POST_STARTUP_DELAY_S)
        params_payload.setdefault("post_output_select_delay_s", DEFAULT_POST_OUTPUT_SELECT_DELAY_S)

        if initialize_ethernet:
            self.initialize_ethernet_session(
                line_input_mode=line_input_mode,
                timeout=command_timeout,
            )

        return self.run_current_test(
            CurrentTestParameters(**params_payload),
            command_timeout=command_timeout,
            poll_interval=poll_interval,
            test_timeout=test_timeout,
            on_sample=on_sample,
        )

    def run_current_test(
        self,
        params: CurrentTestParameters,
        *,
        command_timeout: Optional[float] = None,
        poll_interval: Optional[float] = None,
        test_timeout: Optional[float] = None,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
    ) -> TestResult:
        effective_command_timeout = command_timeout or self.command_timeout
        effective_poll_interval = poll_interval or self.poll_interval
        effective_test_timeout = test_timeout or (
            params.duration_ms / 1000.0 + DEFAULT_TEST_TIMEOUT_MARGIN_S
        )

        try:
            self._prepare_test_start(params, timeout=effective_command_timeout)
            if params.post_startup_delay_s > 0:
                self.logger.info(
                    "Sleeping %.3fs after startup before test sequence", params.post_startup_delay_s
                )
                time.sleep(params.post_startup_delay_s)
            if params.preselect_output_before_sequence:
                self._preselect_output(params, timeout=effective_command_timeout)
            sequence = build_current_test_sequence(params)
            setup_commands = sequence[:-1]
            apply_command = sequence[-1]
            for index, command in enumerate(setup_commands):
                command_name = canonical_command_name(command)
                expects_response = command_name in {"QSmpl", "QReclose", "QRY", "QCFG"}
                self.send_command(
                    command,
                    expect_response=expects_response,
                    timeout=effective_command_timeout,
                )
                self._apply_post_command_delay(
                    params, sequence=sequence, index=index, command=command
                )
            if params.preflight_check_before_apply:
                expected_output = (
                    params.output_channel if params.output_channel is not None else params.tap
                )
                self._run_preflight_check(
                    timeout=effective_command_timeout,
                    expected_output=expected_output,
                )
            self.send_command(
                apply_command,
                expect_response=False,
                timeout=effective_command_timeout,
            )
            return self._poll_test_until_complete(
                params=params,
                timeout=effective_test_timeout,
                poll_interval=effective_poll_interval,
                on_sample=on_sample,
            )
        except KeyboardInterrupt as exc:
            self._safe_abort("Keyboard interrupt")
            raise Spi500AbortError("Test interrupted by user.") from exc
        except Exception:
            self._safe_abort("Test failed")
            raise

    def run_curve_test(
        self,
        definition: Spi500CurveTestDefinition,
        *,
        initialize_ethernet: bool = False,
        line_input_mode: int = 240,
        send_startup: bool = False,
        initialize_timeout: Optional[float] = None,
        command_timeout: Optional[float] = None,
        poll_interval: Optional[float] = None,
        test_timeout: Optional[float] = None,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
    ) -> Spi500CurveTestResult:
        if initialize_ethernet:
            self.initialize_ethernet_session(
                line_input_mode=line_input_mode,
                timeout=initialize_timeout,
                send_startup=send_startup,
            )

        original_command_timeout = self.command_timeout
        original_poll_interval = self.poll_interval
        if command_timeout is not None:
            self.command_timeout = command_timeout
        if poll_interval is not None:
            self.poll_interval = poll_interval

        try:
            executor = Spi500CurveTestExecutor(self)
            return executor.run(
                definition,
                on_sample=on_sample,
                test_timeout_override=test_timeout,
            )
        finally:
            self.command_timeout = original_command_timeout
            self.poll_interval = original_poll_interval

    def _prepare_test_start(self, params: CurrentTestParameters, *, timeout: float) -> None:
        if not params.recover_initial_abort:
            return
        initial_status = self._get_recent_cached_status(max_age_s=1.0)
        if initial_status is None:
            try:
                initial_status = self.query_idle_status(timeout=timeout)
            except Spi500Error:
                return
        if initial_status.state != "ABORT":
            return
        self.logger.info(
            "SPI500 reported initial ABORT state; attempting cleanup before test start"
        )
        with suppress(Spi500Error):
            self.abort(timeout=timeout)
        if params.abort_recovery_delay_s > 0:
            time.sleep(params.abort_recovery_delay_s)

    def _preselect_output(self, params: CurrentTestParameters, *, timeout: float) -> None:
        selected_output = params.output_channel if params.output_channel is not None else params.tap
        command = build_output_select_command(
            output_channel=selected_output,
            num_boosters=params.num_boosters,
            booster_mode=params.booster_mode,
            full_sample_feedback=params.full_sample_feedback,
        )
        self.send_command(command, expect_response=False, timeout=timeout)
        if params.post_output_select_delay_s > 0:
            self.logger.info(
                "Sleeping %.3fs after output preselect %s",
                params.post_output_select_delay_s,
                command.rstrip(),
            )
            time.sleep(params.post_output_select_delay_s)

    def _run_preflight_check(self, *, timeout: float, expected_output: int) -> None:
        try:
            status = self.query_idle_status(timeout=timeout)
        except Spi500Error:
            return
        if status.state != "ABORT" or not status.error_name:
            return

        detail = status.error_detail or "SPI500 reported a preflight abort condition."
        if status.otap is not None and status.otap != expected_output:
            detail = (
                f"{detail} Session reports OT:{status.otap} while the requested output is "
                f"{expected_output}."
            )
        raise Spi500AbortError(
            f"SPI500 preflight check blocked APPLYI [{status.error_name}]: {detail}"
        )

    def _apply_post_command_delay(
        self,
        params: CurrentTestParameters,
        *,
        sequence: List[str],
        index: int,
        command: str,
    ) -> None:
        delay_s = 0.0
        normalized = normalize_command(command)
        command_name = canonical_command_name(normalized)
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
            self.logger.info("Sleeping %.3fs after %s", delay_s, normalized.rstrip())
            time.sleep(delay_s)

    def _cache_status(self, status: SpiStatus) -> None:
        self._cached_status = status
        self._cached_status_at = time.monotonic()

    def _get_recent_cached_status(self, *, max_age_s: float) -> Optional[SpiStatus]:
        if self._cached_status is None or self._cached_status_at is None:
            return None
        if time.monotonic() - self._cached_status_at > max_age_s:
            return None
        return self._cached_status

    def _poll_test_until_complete(
        self,
        *,
        params: CurrentTestParameters,
        timeout: float,
        poll_interval: float,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
    ) -> TestResult:
        started = time.monotonic()
        history: List[TestStateSample] = []
        last_status: Optional[Union[SpiStatus, SpiRecloseStatus]] = None
        last_raw_response = ""
        transient_poll_failures = 0

        while True:
            loop_started = time.monotonic()
            if time.monotonic() - started > timeout:
                if history:
                    last_state = history[-1].state
                    raise Spi500TimeoutError(
                        "Timed out waiting for test completion after "
                        f"{timeout:.2f}s. Last observed state was {last_state!r}."
                    )
                raise Spi500TimeoutError(
                    f"Timed out waiting for test completion after {timeout:.2f}s."
                )

            try:
                result = self.send_command(
                    "QRECLOSE", timeout=max(self.command_timeout, poll_interval + 0.2)
                )
            except Spi500TimeoutError:
                if history:
                    transient_poll_failures += 1
                    last_state = history[-1].state
                    self.logger.warning(
                        "SPI500 missed QRECLOSE response during active test after state %s; "
                        "keeping session alive and retrying (%s).",
                        last_state,
                        transient_poll_failures,
                    )
                    remaining_sleep = poll_interval - (time.monotonic() - loop_started)
                    if remaining_sleep > 0:
                        time.sleep(remaining_sleep)
                    continue
                raise
            transient_poll_failures = 0
            raw = result.response
            last_raw_response = raw
            status: Optional[Union[SpiStatus, SpiRecloseStatus]] = None
            try:
                parsed_status = parse_status_response(raw)
            except Spi500ParseError:
                state = infer_state(raw)
                if state is None:
                    raise
            else:
                status = parsed_status
                last_status = parsed_status
                state = parsed_status.state

            if state:
                self._record_test_sample(
                    history=history,
                    state=state,
                    status=status,
                    raw=raw,
                    on_sample=on_sample,
                )
                if state in TERMINAL_STATES:
                    return self._build_test_result(
                        params=params,
                        state=state,
                        history=history,
                        last_status=last_status,
                        last_raw=last_raw_response,
                    )

            try:
                pending = self._read_response(
                    timeout=poll_interval,
                    idle_gap=self.read_idle_gap,
                    expected_pattern=None,
                    allow_empty=True,
                )
            except Spi500TimeoutError:
                pending = ""

            if pending:
                last_raw_response = pending
                final_state = infer_state(pending)
                if final_state in TERMINAL_STATES:
                    parsed_final = None
                    with suppress(Spi500ParseError):
                        parsed_final = parse_status_response(pending)
                    if parsed_final is not None:
                        last_status = parsed_final
                    self._record_test_sample(
                        history=history,
                        state=final_state,
                        status=parsed_final,
                        raw=pending,
                        on_sample=on_sample,
                    )
                    return self._build_test_result(
                        params=params,
                        state=final_state,
                        history=history,
                        last_status=last_status,
                        last_raw=last_raw_response,
                    )

            remaining_sleep = poll_interval - (time.monotonic() - loop_started)
            if remaining_sleep > 0:
                time.sleep(remaining_sleep)

    def _record_test_sample(
        self,
        *,
        history: List[TestStateSample],
        state: str,
        status: Optional[Union[SpiStatus, SpiRecloseStatus]],
        raw: str,
        on_sample: Optional[Callable[[TestStateSample], None]] = None,
    ) -> None:
        sample = TestStateSample(
            state=state,
            timestamp_monotonic=time.monotonic(),
            elapsed_s=_extract_elapsed_s(status),
            ac=getattr(status, "ac", None),
            sac=getattr(status, "sac", None),
            raw=clean_response(raw),
        )
        history.append(sample)
        if on_sample is not None:
            on_sample(sample)

    def _build_test_result(
        self,
        *,
        params: CurrentTestParameters,
        state: str,
        history: List[TestStateSample],
        last_status: Optional[Union[SpiStatus, SpiRecloseStatus]],
        last_raw: str,
    ) -> TestResult:
        success = state in {"DONE", "TRIP"}
        if state == "ABORT":
            abort_status = self._fetch_abort_status_snapshot() or last_status
            detail = ""
            if isinstance(abort_status, SpiStatus) and abort_status.error_detail:
                detail = f" [{abort_status.error_name}: {abort_status.error_detail}]"
            raw_text = clean_response(getattr(abort_status, "raw", last_raw))
            raise Spi500AbortError(f"SPI500 reported ABORT: {raw_text}{detail}")
        t_real_s, timing_source = _extract_t_real_s(last_status)
        sample_log = self._collect_sample_log() if params.collect_sample_log else []
        return TestResult(
            success=success,
            final_state=state,
            total_time_s=_extract_elapsed_s(last_status),
            t_real_s=t_real_s,
            timing_source=timing_source,
            measured_current_ac=getattr(last_status, "ac", None),
            measured_current_sac=getattr(last_status, "sac", None),
            current=params.current,
            output_channel=(
                params.output_channel if params.output_channel is not None else params.tap
            ),
            num_boosters=params.num_boosters,
            last_raw_response=clean_response(last_raw),
            history=history,
            sample_log=sample_log,
            final_status=last_status,
            notes=[
                (
                    "Final response may arrive outside QRECLOSE polling, as observed "
                    "in the reference logs."
                ),
                (
                    "t_real_s is derived from device telemetry when available, "
                    "avoiding wall-clock timing."
                ),
            ],
        )

    def _collect_sample_log(self, *, max_chunks: int = 8) -> List[SpiSampleEvent]:
        chunks: list[str] = []
        try:
            first = self.send_command("QSmpl", timeout=self.command_timeout).response
        except Spi500Error:
            return []
        if first:
            chunks.append(first)

        for _ in range(max_chunks):
            try:
                chunk = self.send_command("QSmpl,next", timeout=self.command_timeout).response
            except Spi500Error:
                break
            cleaned = clean_response(chunk)
            if not cleaned:
                break
            chunks.append(cleaned)
            if "OverCnt" not in cleaned and "DflRms" not in cleaned and "ftap" not in cleaned:
                break

        events = []
        for chunk in chunks:
            events.extend(parse_qsmpl_log(chunk))
        return events

    def _safe_abort(self, reason: str) -> None:
        self.logger.warning("Attempting ABORT after failure: %s", reason)
        try:
            self.abort(timeout=1.0)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("ABORT failed: %s", exc)

    def _fetch_abort_status_snapshot(self) -> Optional[SpiStatus]:
        try:
            status = self.query_idle_status(timeout=min(1.0, self.command_timeout))
        except Spi500Error:
            return None
        return status if status.state == "ABORT" else None

    def _read_response(
        self,
        *,
        timeout: Optional[float] = None,
        idle_gap: Optional[float] = None,
        expected_pattern: Optional[str] = None,
        allow_empty: bool = False,
    ) -> str:
        self._ensure_connected()
        assert self._sock is not None
        total_timeout = timeout if timeout is not None else self.command_timeout
        idle_timeout = idle_gap if idle_gap is not None else self.read_idle_gap
        started = time.monotonic()
        last_data_at: Optional[float] = None
        buffer = bytearray()

        while True:
            now = time.monotonic()
            if now - started > total_timeout:
                if buffer or allow_empty:
                    break
                raise Spi500TimeoutError(
                    f"No SPI500 response received within {total_timeout:.2f}s."
                )

            try:
                chunk = self._sock.recv(DEFAULT_SOCKET_CHUNK_SIZE)
            except (TimeoutError, socket.timeout):
                # On Python <= 3.9 ``socket.timeout`` is a distinct OSError subclass,
                # not an alias of ``TimeoutError`` (aliased only from 3.10). Catch both
                # so a per-recv timeout keeps polling instead of aborting the read.
                if buffer and last_data_at is not None and now - last_data_at >= idle_timeout:
                    break
                if allow_empty and not buffer and now - started >= total_timeout:
                    return ""
                continue
            except OSError as exc:
                raise Spi500ConnectionError(f"Failed while reading SPI500 response: {exc}") from exc

            if not chunk:
                if buffer or allow_empty:
                    break
                raise Spi500ConnectionError("SPI500 closed the connection.")

            buffer.extend(chunk)
            last_data_at = time.monotonic()
            text = buffer.decode("ascii", errors="replace")
            if expected_pattern and expected_pattern in clean_response(text):
                break
            if ";" in text:
                break

        response = buffer.decode("ascii", errors="replace")
        cleaned = clean_response(response)
        if cleaned:
            self._log_traffic("RX", cleaned)
        return cleaned

    def _ensure_connected(self) -> None:
        if self._sock is None:
            raise Spi500ConnectionError("SPI500 client is not connected.")

    def _log_traffic(self, direction: str, payload: str) -> None:
        message = f"{direction} {'>' if direction == 'TX' else '<'} {payload}"
        self.logger.debug(message)
        if self.session_log_path:
            with open(self.session_log_path, "a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {"ts": datetime.now().isoformat(), "dir": direction, "payload": payload}
                    )
                    + "\n"
                )

    def _terminate_socket(self, sock: socket.socket) -> None:
        previous_socket = self._sock
        self._sock = sock
        try:
            # Bench logs consistently end the Ethernet bootstrap with `su;`.
            # Mirroring that here is a best-effort attempt to let the SPI500
            # release the active TCP session before the local socket is closed.
            self.send_command("su", expect_response=False, timeout=1.0)
            time.sleep(self.DISCONNECT_SETTLE_DELAY_S)
        finally:
            self._sock = previous_socket


def _extract_elapsed_s(
    status: Optional[Union[SpiStatus, SpiRecloseStatus]]
) -> Optional[float]:
    if status is None:
        return None
    if isinstance(status, SpiRecloseStatus):
        return status.ms_total_time / 1000.0 if status.ms_total_time is not None else None
    return status.time_s


def _extract_t_real_s(
    status: Optional[Union[SpiStatus, SpiRecloseStatus]]
) -> tuple[Optional[float], Optional[str]]:
    if status is None:
        return None, None
    if isinstance(status, SpiRecloseStatus) and status.ms_total_time is not None:
        return status.ms_total_time / 1000.0, "QRECLOSE_MS_TOTAL_TIME"
    if isinstance(status, SpiStatus) and status.time_s is not None:
        return status.time_s, "QRY_TIME"
    return None, None
