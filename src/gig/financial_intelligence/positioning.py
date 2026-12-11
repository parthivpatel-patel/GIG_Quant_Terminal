"""Original-byte citations for a fixed CFTC disaggregated WTI report archive."""
from __future__ import annotations

import json

from gig.data.energy_positioning import read_energy_evidence

LABELS = {
    "producer_merchant": "Producer and merchant",
    "swap_dealer": "Swap dealer",
    "managed_money": "Managed money",
    "other_reportable": "Other reportable",
    "nonreportable": "Nonreportable",
}
NORMALIZATION = "GIG_CFTC_WEEKLY_JSON_POSITION_RENDERING_V1"


def wti_document():
    raw, source, rows = read_energy_evidence()
    # The pinned government export places exactly one JSON object on each line.
    # Keep byte offsets into that file. Re-encoding parsed JSON changes the source.
    lines = raw.splitlines(keepends=True)
    passages = []
    offset = 0
    for index, (line, row) in enumerate(zip(lines, rows, strict=True)):
        content = line.rstrip(b"\r\n")
        prefix = b"[" if index == 0 else b","
        suffix = b"}]" if index == len(rows) - 1 else b"}"
        if not content.startswith(prefix + b"{") or not content.endswith(suffix):
            raise ValueError("unsupported WTI source record framing")
        start = offset + len(prefix)
        end = offset + len(content) - int(index == len(rows) - 1)
        if json.loads(raw[start:end])["id"] != row["report_id"]:
            raise ValueError("WTI source and normalized record identities differ")
        sentences = [f"CFTC WTI crude oil futures positioning for {row['report_date']}.",
                     f"NYMEX contract 067651. Report {row['report_id']}. Open interest {row['open_interest']} contracts."]
        for category in row["categories"]:
            sentences.append(f"{LABELS[category['id']]} reported long {category['long']} and short {category['short']} contracts. "
                             f"GIG calculated net {category['net']} contracts.")
        passages.append({"text": " ".join(sentences), "source_start": start, "source_end": end,
                         "observation_date": row["report_date"]})
        offset += len(line)
    return raw, {"namespace": "OFFICIAL_CFTC_DISAGGREGATED_FUTURES", "title": "CFTC 2023 weekly WTI futures positioning",
                 "source_url": source["source_url"], "license": "US_GOVERNMENT_PUBLIC_DOMAIN",
                 "license_evidence_url": source["license_url"], "license_note": source["attribution"],
                 "source_acquired_at": source["acquired_at"], "publication_time": None, "publication_state": "UNKNOWN",
                 "classification": "HISTORICAL", "normalization": NORMALIZATION, "raw_sha256": source["raw_sha256"]}, passages
