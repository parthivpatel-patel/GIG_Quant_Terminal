"""Pinned disaggregated CFTC WTI futures report, validated before offline research."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from gig.data.cftc_positions import MAX_BYTES, WTI, normalize_rows

FIXTURE = Path(__file__).parents[1] / "research_org/fixtures/observed_cftc_wti_2023.json"
PROVENANCE = FIXTURE.with_suffix(".metadata.json")
RAW_SHA256 = "654e02cbed82a6077bdea93af36d05c7d99324e99b135bdaf5fc722d49ab676c"
METADATA_SHA256 = "3a34e63d719750a45088d705a52b343c9eca8dd805cb951d44bbf3678a2eecb4"


def load_energy_positions() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with FIXTURE.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    with PROVENANCE.open("rb") as stream:
        metadata = stream.read(20001)
    if (len(raw) > MAX_BYTES or len(metadata) > 20000 or hashlib.sha256(raw).hexdigest() != RAW_SHA256
            or hashlib.sha256(metadata).hexdigest() != METADATA_SHA256):
        raise ValueError("WTI positioning evidence hash mismatch")
    source = json.loads(metadata)
    if (source["dataset_id"] != "72hh-3qpy" or source["contract_market_code"] != WTI.code
            or source["raw_sha256"] != RAW_SHA256 or source["point_in_time_backtest_eligible"] is not False):
        raise ValueError("WTI source identity mismatch")
    rows = normalize_rows(json.loads(raw), identity=WTI)
    if [row["report_week"] for row in rows] != list(range(1, 53)):
        raise ValueError("complete 2023 disaggregated WTI reporting weeks required")
    return source, rows
