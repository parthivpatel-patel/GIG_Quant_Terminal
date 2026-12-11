"""Reviewed original 2023 Treasury source and acquisition receipt shared across consumers."""
from __future__ import annotations

import json
from importlib.resources.abc import Traversable
from typing import Any

from gig.artifacts import read_pinned_bytes

METADATA_SHA256 = "61c4de1c76a561b61da0fa26a47b5fb5b205ee77e7f1819c8b77e9d7a4ed4042"
SHA256 = "99f80b80cfeff0a93e339735d72672080d9209073b5fe814c1252e88d1428227"


def read_reference(xml: Traversable, receipt: Traversable) -> tuple[bytes, dict[str, Any]]:
    raw = read_pinned_bytes(xml, 500_000, SHA256)
    metadata = json.loads(read_pinned_bytes(receipt, 20_000, METADATA_SHA256))
    if metadata["sha256"] != SHA256 or metadata["license"] != "http://creativecommons.org/publicdomain/zero/1.0/":
        raise ValueError("Treasury source or permission identity mismatch")
    return raw, metadata
