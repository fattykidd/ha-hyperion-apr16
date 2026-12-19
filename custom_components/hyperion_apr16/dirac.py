"""
Dirac Live slots of the AudioControl Hyperion APR-16, as the processor's Atlas service describes them.

The processor answers GetDiracFilterSlots with a protobuf message: one message per slot, holding the slot's index
(field 1, left out for slot 0) and the name the user gave it (field 2). This module reads that, and builds the
request that selects a slot.
"""

from __future__ import annotations

import re

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_MAX_DEPTH = 4


def slot_payload(slot_index: int) -> bytes:
    """
    The SetDiracFilterSlot request that selects a slot: the slot index (field 1, left out for slot 0) and
    "sync the input" (field 2) set to true.
    """
    index = _encode_varint(slot_index) if slot_index else b""
    return (b"\x08" + index if index else b"") + b"\x10\x01"


def parse_slot_names(body: bytes) -> dict[int, str]:
    """
    Pull the slots out of a GetDiracFilterSlots reply: slot index to the name the user gave it.

    Names can be any length and two slots can share one. The slots may sit inside an outer message, so every
    message in the reply is looked at.
    """
    names: dict[int, str] = {}
    _collect_slots(body, names, depth=0)
    return dict(sorted(names.items()))


def slot_labels(names: dict[int, str], active: int | None = None) -> dict[int, str]:
    """
    What to call each slot in Home Assistant: slot index to a label that is unique.

    Slots keep the name the user gave them. Two slots with the same name get their position added, because a
    select can't tell two identical options apart. The active slot is always listed, named or not.
    """
    labels = dict(names)
    if isinstance(active, int) and not isinstance(active, bool) and active >= 0:
        labels.setdefault(active, f"Slot {active + 1}")
    counts = {name: list(labels.values()).count(name) for name in labels.values()}
    return {
        index: f"{name} (slot {index + 1})" if counts[name] > 1 else name
        for index, name in sorted(labels.items())
    }


# --------------------------------------------------------------------------- protobuf reading


def _encode_varint(value: int) -> bytes:
    out = bytearray()
    while True:
        low = value & 0x7F
        value >>= 7
        if value:
            out.append(low | 0x80)
        else:
            out.append(low)
            return bytes(out)


def _read_varint(data: bytes, pos: int) -> tuple[int, int]:
    """Read a varint. Raises IndexError if the data ends inside it."""
    result = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return result, pos


def _read_fields(data: bytes) -> list[tuple[int, int | bytes]] | None:
    """Every (field number, value) of a message: numbers for varints, bytes for the rest. None if it isn't one."""
    fields: list[tuple[int, int | bytes]] = []
    pos = 0
    try:
        while pos < len(data):
            key, pos = _read_varint(data, pos)
            number, wire = key >> 3, key & 7
            if number == 0:
                return None
            if wire == 0:
                value, pos = _read_varint(data, pos)
                fields.append((number, value))
            elif wire == 2:
                length, pos = _read_varint(data, pos)
                if pos + length > len(data):
                    return None
                fields.append((number, data[pos : pos + length]))
                pos += length
            elif wire == 1:
                pos += 8
            elif wire == 5:
                pos += 4
            else:
                return None
    except IndexError:
        return None
    return fields if pos == len(data) else None


def _as_text(value: int | bytes) -> str | None:
    """The text in a field, or None if it isn't readable text."""
    if not isinstance(value, bytes):
        return None
    try:
        text = value.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not text or _CONTROL_CHARS.search(text):
        return None
    return text.strip() or None


def _collect_slots(data: bytes, names: dict[int, str], depth: int) -> None:
    fields = _read_fields(data)
    if fields is None or depth > _MAX_DEPTH:
        return

    name = next((text for number, value in fields if number == 2 and (text := _as_text(value))), None)
    if name is not None:
        index = next((value for number, value in fields if number == 1 and isinstance(value, int)), 0)
        names.setdefault(index, name)
        return

    for _, value in fields:
        if isinstance(value, bytes):
            _collect_slots(value, names, depth + 1)
