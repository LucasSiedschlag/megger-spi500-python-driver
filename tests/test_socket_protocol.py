from __future__ import annotations

import logging
import unittest
from typing import List, Union
from unittest.mock import patch

from spi500_client.client import Spi500Client
from spi500_client.exceptions import Spi500ConnectionError


class FakeSocket:
    def __init__(self, recv_events: List[Union[bytes, Exception]]) -> None:
        self.recv_events = list(recv_events)
        self.sent: list[bytes] = []

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def recv(self, size: int) -> bytes:
        if not self.recv_events:
            raise TimeoutError()
        event = self.recv_events.pop(0)
        if isinstance(event, Exception):
            raise event
        return event


class SocketProtocolTests(unittest.TestCase):
    def test_send_command_handles_fragmented_semicolon_terminated_response(self) -> None:
        client = Spi500Client("127.0.0.1", logger=logging.getLogger("test"))
        fake_socket = FakeSocket([b"APPLYI,WA", b"IT ,NDX:0;", b"ignored"])
        client._sock = fake_socket  # type: ignore[assignment]
        client._log_traffic = lambda direction, payload: None  # type: ignore[method-assign]

        result = client.send_command("QRECLOSE")

        self.assertEqual(fake_socket.sent, [b"QRECLOSE;"])
        self.assertEqual(result.response, "APPLYI,WAIT ,NDX:0")

    def test_read_response_can_finish_after_idle_gap_without_terminator(self) -> None:
        client = Spi500Client(
            "127.0.0.1",
            command_timeout=1.0,
            read_idle_gap=0.05,
            logger=logging.getLogger("test"),
        )
        client._sock = FakeSocket([b"APPLYI,WAIT ,NDX:0", TimeoutError()])  # type: ignore[assignment]
        client._log_traffic = lambda direction, payload: None  # type: ignore[method-assign]

        monotonic_values = iter([0.0, 0.01, 0.02, 0.10, 0.11])
        with patch(
            "spi500_client.client.time.monotonic", side_effect=lambda: next(monotonic_values)
        ):
            response = client._read_response(timeout=1.0, idle_gap=0.05)

        self.assertEqual(response, "APPLYI,WAIT ,NDX:0")

    def test_read_response_raises_connection_error_when_socket_closes_immediately(self) -> None:
        client = Spi500Client("127.0.0.1", logger=logging.getLogger("test"))
        client._sock = FakeSocket([b""])  # type: ignore[assignment]
        client._log_traffic = lambda direction, payload: None  # type: ignore[method-assign]

        with self.assertRaises(Spi500ConnectionError):
            client._read_response(timeout=0.2, idle_gap=0.01)
