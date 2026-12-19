"""Reading the Dirac slots the processor reports."""

from __future__ import annotations

import pytest

from custom_components.hyperion_apr16.dirac import (
    parse_slot_names,
    slot_labels,
    slot_payload,
)


def slot(name: str, index: int = 0, extra: bytes = b"") -> bytes:
    raw = name.encode()
    message = (b"\x08" + bytes([index]) if index else b"") + b"\x12" + bytes([len(raw)]) + raw + extra
    return b"\x0a" + bytes([len(message)]) + message


def test_names_of_any_length_are_read() -> None:
    body = slot("A") + slot("4dB current", 1) + slot("A name that is much longer than eleven characters", 2)

    assert parse_slot_names(body) == {
        0: "A",
        1: "4dB current",
        2: "A name that is much longer than eleven characters",
    }


def test_a_fourth_slot_is_read() -> None:
    assert parse_slot_names(slot("One") + slot("Two", 1) + slot("Three", 2) + slot("Four", 3))[3] == "Four"


def test_two_slots_can_share_a_name() -> None:
    assert parse_slot_names(slot("Same") + slot("Same", 1)) == {0: "Same", 1: "Same"}


def test_slots_are_listed_in_slot_order() -> None:
    assert list(parse_slot_names(slot("Two", 1) + slot("One"))) == [0, 1]


def test_other_fields_of_a_slot_are_ignored() -> None:
    assert parse_slot_names(slot("Movies", 1, extra=b"\x1a\x04abcd")) == {1: "Movies"}


def test_slots_inside_an_outer_message_are_found() -> None:
    inner = slot("Movies") + slot("Music", 1)
    assert parse_slot_names(b"\x0a" + bytes([len(inner)]) + inner) == {0: "Movies", 1: "Music"}


@pytest.mark.parametrize("body", [b"", b"\xff\xff\xff", b"\x12\x05ab", b"not a protobuf reply"])
def test_a_reply_that_is_not_slots_gives_no_names(body: bytes) -> None:
    assert parse_slot_names(body) == {}


def test_text_with_control_characters_is_not_a_name() -> None:
    assert parse_slot_names(slot("bad\x01name")) == {}


def test_labels_keep_the_names_the_user_gave() -> None:
    assert slot_labels({0: "Movies", 1: "Music"}) == {0: "Movies", 1: "Music"}


def test_labels_of_slots_sharing_a_name_are_told_apart() -> None:
    assert slot_labels({0: "Same", 1: "Same", 2: "Other"}) == {0: "Same (slot 1)", 1: "Same (slot 2)", 2: "Other"}


def test_the_active_slot_is_listed_even_without_a_name() -> None:
    assert slot_labels({0: "Movies"}, active=3) == {0: "Movies", 3: "Slot 4"}


@pytest.mark.parametrize("active", [None, -1, True])
def test_an_unusable_active_slot_adds_nothing(active: object) -> None:
    assert slot_labels({0: "Movies"}, active=active) == {0: "Movies"}  # type: ignore[arg-type]


@pytest.mark.parametrize(("index", "body"), [(0, "1001"), (1, "08011001"), (2, "08021001"), (130, "0882011001")])
def test_the_select_request_carries_the_slot_index(index: int, body: str) -> None:
    assert slot_payload(index) == bytes.fromhex(body)
