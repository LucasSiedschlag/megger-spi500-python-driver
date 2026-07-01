"""TCP client for Megger SPI500 ASCII protocol."""

from .client import Spi500Client
from .curve import (
    Spi500CurvePointDefinition,
    Spi500CurvePointResult,
    Spi500CurveTestDefinition,
    Spi500CurveTestExecutor,
    Spi500CurveTestResult,
)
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
from .protocol import CurrentTestParameters

__all__ = [
    "CommandResult",
    "CurrentTestParameters",
    "Spi500AbortError",
    "Spi500Client",
    "Spi500ConnectionError",
    "Spi500CurvePointDefinition",
    "Spi500CurvePointResult",
    "Spi500CurveTestDefinition",
    "Spi500CurveTestExecutor",
    "Spi500CurveTestResult",
    "Spi500Error",
    "Spi500ParseError",
    "Spi500ProtocolError",
    "Spi500SessionBusyError",
    "Spi500TimeoutError",
    "SpiConfig",
    "SpiRecloseStatus",
    "SpiSampleEvent",
    "SpiStatus",
    "TestResult",
    "TestStateSample",
]
