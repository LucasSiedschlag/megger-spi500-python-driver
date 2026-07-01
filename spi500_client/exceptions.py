class Spi500Error(Exception):
    """Base exception for the SPI500 client."""


class Spi500ConnectionError(Spi500Error):
    """Raised when a TCP connection cannot be established or used."""


class Spi500TimeoutError(Spi500Error):
    """Raised when the equipment does not respond within the configured timeout."""


class Spi500ProtocolError(Spi500Error):
    """Raised when a protocol-level expectation is not met."""


class Spi500SessionBusyError(Spi500ProtocolError):
    """Raised when the SPI500 reports that another TCP session is already active."""


class Spi500ParseError(Spi500Error):
    """Raised when a response cannot be parsed safely."""


class Spi500AbortError(Spi500Error):
    """Raised when a running test ends in ABORT or another terminal error state."""
