"""Single- and multi-market source vintages are independently bound to reviewed evidence."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from gig.artifacts import read_pinned_bytes
from gig.data import cftc_positions as fx
from gig.data.energy_positioning import load_energy_positions
from gig.data.equity_positioning import load_equity_positions
from gig.service.energy_positioning import energy_positioning_contract
from gig.service.equity_positioning import equity_positioning_contract
from gig.service.positioning import co_positioning_contract, positioning_contract


def test_cutoff_equality_and_nanosecond_before_each_saved_acquisition():
    for load, read in ((fx.load_positions, positioning_contract),
                       (load_equity_positions, equity_positioning_contract),
                       (load_energy_positions, energy_positioning_contract)):
        source, _ = load()
        at = pd.Timestamp(source["acquired_at"])
        before = read(as_of=(at-pd.Timedelta(1, "ns")).isoformat()).to_dict()
        assert before["state"] == "UNAVAILABLE" and before["data"] is None
        assert read(as_of=at.isoformat()).to_dict() == read().to_dict()
        with pytest.raises(ValueError):
            read(as_of="2023-01-03")
    later = load_equity_positions()[0]["acquired_at"]
    assert co_positioning_contract(as_of=later).to_dict()["state"] == "AVAILABLE"
    assert co_positioning_contract(as_of=fx.load_positions()[0]["acquired_at"]).to_dict()["state"] == "UNAVAILABLE"


def test_changed_euro_fx_clock_or_mutually_consistent_modified_files_are_withheld(tmp_path):
    raw = fx.FIXTURE.read_bytes()
    metadata = json.loads(fx.PROVENANCE.read_bytes())
    metadata["acquired_at"] = "2023-01-01T00:00:00Z"
    receipt = tmp_path/"source.json"
    receipt.write_text(json.dumps(metadata))
    with patch.object(fx, "PROVENANCE", receipt):
        assert positioning_contract().to_dict()["state"] == "UNAVAILABLE"
    raw += b" "
    fixture = tmp_path/"observations.json"
    fixture.write_bytes(raw)
    metadata["raw_sha256"] = hashlib.sha256(raw).hexdigest()
    receipt.write_text(json.dumps(metadata))
    with patch.object(fx, "FIXTURE", fixture), patch.object(fx, "PROVENANCE", receipt):
        assert fx.dataset_readiness()["state"] == "UNAVAILABLE"
        assert co_positioning_contract().to_dict()["state"] == "UNAVAILABLE"


def test_reader_limits_bytes_before_parsing():
    with pytest.raises(ValueError, match="limit"):
        read_pinned_bytes(Path("unused"), -2, "0"*64)

    class Bounded(io.BytesIO):
        def read(self, size=-1):
            assert size == 17
            return super().read(size)
    with patch.object(Path, "open", return_value=Bounded(b"x"*100)), pytest.raises(ValueError):
        read_pinned_bytes(Path("unused"), 16, "0"*64)


def test_treasury_clock_change_is_rejected_by_admission_and_experiment(tmp_path):
    from gig.research_org import template_catalog, treasury_experiment

    receipt = tmp_path / "receipt.json"
    meta = json.loads(treasury_experiment.PROVENANCE.read_bytes())
    meta["retrieved_at"] = "2023-01-03T00:00:00Z"
    receipt.write_text(json.dumps(meta))
    with patch.object(template_catalog, "PROVENANCE", receipt):
        ready = template_catalog.dataset_readiness(meta["dataset_id"])
        assert ready["state"] == "ERROR" and ready["sha256"] is None
    with patch.object(treasury_experiment, "PROVENANCE", receipt), pytest.raises(RuntimeError, match="hash mismatch"):
        treasury_experiment.run_treasury()
