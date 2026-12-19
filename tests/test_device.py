"""The device client's lookups that need several requests."""

from __future__ import annotations

from typing import Any, Self
from unittest.mock import AsyncMock

import pytest
from aiohttp import ClientConnectionError

from custom_components.hyperion_apr16.config import APR16Config
from custom_components.hyperion_apr16.device import Apr16, parse_dirac_filtering


class FakeResponse:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def json(self) -> dict[str, Any]:
        return self._body


class FakeSession:
    """Answers GET /api/atlas/input/name?input=N from a table; a missing entry is a lost connection."""

    def __init__(self, names: dict[int, dict[str, Any]]) -> None:
        self._names = names
        self.requests: list[str] = []

    def get(self, url: str, **_: Any) -> FakeResponse:
        self.requests.append(url)
        input_id = int(url.rsplit("=", 1)[1])
        if input_id not in self._names:
            raise ClientConnectionError("no answer")
        return FakeResponse(200, self._names[input_id])


def make_device(session: FakeSession) -> Apr16:
    config = APR16Config(identifier="id", name="APR", address="192.168.1.50", port=8080)
    return Apr16(device_config=config, session=session)


async def test_the_custom_input_names_are_collected() -> None:
    session = FakeSession({i: {"name": f"Input {i}"} for i in range(1, 17)})

    names = await make_device(session).async_get_input_names()

    assert names == {i: f"Input {i}" for i in range(1, 17)}
    assert session.requests[0] == "http://192.168.1.50:8080/api/atlas/input/name?input=1"


async def test_inputs_without_a_name_are_left_out() -> None:
    table = {i: {"name": ""} for i in range(1, 17)}
    table[3] = {"name": "Apple TV"}

    names = await make_device(FakeSession(table)).async_get_input_names()

    assert names == {3: "Apple TV"}


async def test_the_lookup_stops_when_the_processor_stops_answering() -> None:
    session = FakeSession({1: {"name": "Apple TV"}, 2: {"name": "PS5"}})

    names = await make_device(session).async_get_input_names()

    assert names == {1: "Apple TV", 2: "PS5"}
    assert len(session.requests) == 3  # input 3 got no answer, so it didn't go on to 4


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (bytes.fromhex("08011001"), True),  # field 1 set: filtering on
        (bytes.fromhex("0801"), True),
        (b"", False),  # protobuf leaves out a zero value
        (bytes.fromhex("1001"), False),  # other fields only
        (bytes.fromhex("0800"), False),
    ],
)
def test_the_dirac_filtering_reply_is_read(body: bytes, expected: bool) -> None:
    assert parse_dirac_filtering(body) is expected


class FakeAtlasResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def read(self) -> bytes:
        return self._body


class FakeAtlasSession:
    def __init__(self, response: FakeAtlasResponse | Exception) -> None:
        self._response = response
        self.urls: list[str] = []

    def post(self, url: str, **_: Any) -> FakeAtlasResponse:
        self.urls.append(url)
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


async def test_dirac_filtering_is_asked_of_the_atlas_service() -> None:
    session = FakeAtlasSession(FakeAtlasResponse(200, bytes.fromhex("08011001")))

    assert await make_device(session).async_get_dirac_filtering() is True
    assert session.urls == ["http://192.168.1.50/commands.v1.AtlasService/GetDiracFiltering"]


async def test_dirac_filtering_is_unknown_when_the_processor_says_no() -> None:
    session = FakeAtlasSession(FakeAtlasResponse(503, b""))

    assert await make_device(session).async_get_dirac_filtering() is None


async def test_dirac_filtering_is_unknown_when_the_processor_cannot_be_reached() -> None:
    session = FakeAtlasSession(ClientConnectionError("no answer"))

    assert await make_device(session).async_get_dirac_filtering() is None


class FakeAtlasPostResponse:
    status = 200

    def __init__(self, body: bytes = b"LOUDNESS") -> None:
        self._body = body

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def read(self) -> bytes:
        return self._body

    def raise_for_status(self) -> None:
        return None


class RecordingSession:
    def __init__(self, reply: bytes = b"LOUDNESS") -> None:
        self.reply = reply
        self.posts: list[tuple[str, bytes]] = []

    def post(self, url: str, **kwargs: Any) -> FakeAtlasPostResponse:
        self.posts.append((url, kwargs["data"]))
        return FakeAtlasPostResponse(self.reply)


@pytest.mark.parametrize(("enabled", "body"), [(True, bytes.fromhex("0801")), (False, b"")])
async def test_loudness_is_set_with_the_request_the_processor_expects(enabled: bool, body: bytes) -> None:
    session = RecordingSession()

    assert await make_device(session).async_set_loudness(enabled) is True

    assert session.posts == [("http://192.168.1.50:80/commands.v1.AtlasService/SetDSP2Loudness", body)]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ({"format": "3840x2160@59.94p"}, "3840x2160@59.94p"),
        ({"format": "No Signal"}, "No Signal"),
        ({"format": ""}, "Unknown"),
        ({}, "Unknown"),
        ("not json", "Unknown"),
    ],
)
async def test_the_video_format_is_read(reply: Any, expected: str) -> None:
    device = make_device(FakeSession({}))
    device._send_request = AsyncMock(return_value=reply)

    assert await device.async_get_video_format() == expected
    device._send_request.assert_awaited_once_with("GET", "/v1/videoformat")


async def test_firmware_without_a_video_format_endpoint_does_not_break_the_status() -> None:
    device = make_device(FakeSession({}))
    device._send_request = AsyncMock(side_effect=ClientConnectionError("404"))

    assert await device.async_get_video_format() == "Unknown"


def slot_reply(names: dict[int, str]) -> bytes:
    """What the processor answers to GetDiracFilterSlots: a message per slot, the index left out for slot 0."""
    out = b""
    for index, name in names.items():
        raw = name.encode()
        message = (b"\x08" + bytes([index]) if index else b"") + b"\x12" + bytes([len(raw)]) + raw
        out += b"\x0a" + bytes([len(message)]) + message
    return out


async def test_the_dirac_slot_names_are_read_whatever_their_length() -> None:
    names = {0: "Movies", 1: "Music tuned for the evening", 2: "4dB current"}
    session = RecordingSession(slot_reply(names))

    assert await make_device(session).async_get_dirac_slot_names() == names
    assert session.posts[0][0].endswith("/GetDiracFilterSlots")


async def test_no_dirac_slot_names_are_reported_when_the_processor_cannot_be_reached() -> None:
    class Unreachable:
        def post(self, url: str, **_: Any) -> FakeAtlasPostResponse:
            raise ClientConnectionError("no answer")

    assert await make_device(Unreachable()).async_get_dirac_slot_names() == {}


@pytest.mark.parametrize(
    ("slot", "body"),
    [(0, "1001"), (1, "08011001"), (2, "08021001"), (3, "08031001"), (200, "08c8011001")],
)
async def test_any_dirac_slot_can_be_selected(slot: int, body: str) -> None:
    session = RecordingSession()

    assert await make_device(session).async_set_dirac_filter_slot(slot) is True

    assert session.posts == [("http://192.168.1.50:80/commands.v1.AtlasService/SetDiracFilterSlot", bytes.fromhex(body))]
