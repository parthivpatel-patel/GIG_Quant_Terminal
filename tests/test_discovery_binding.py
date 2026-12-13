"""Screen origin and result types survive deterministic, source-bound replay."""
import sqlite3

import pytest

from gig.service.dataset_workspace import PersistedDatasetWorkspace
from gig.service.research_screen import ResearchScreenWorkspace, _hash
from gig.service.serialization import dumps
from test_persisted_flow_http import seed_flow


@pytest.fixture
def sample(tmp_path):
    data = seed_flow(tmp_path)
    dataset = PersistedDatasetWorkspace(tmp_path).build(data).to_dict()["data"]
    ws = ResearchScreenWorkspace(tmp_path)
    saved = ws.discover({"dataset_id": dataset["dataset_id"], "mode": "momentum",
                         "now": data["as_of"]}).to_dict()["data"]
    screen = ws.load(saved["screen_id"])
    return ws, screen, ws.signals.load(screen["signal_id"])


def _inject(store, document, kind):
    body = {k: v for k, v in document.items() if k != kind+"_id"}
    forged = _hash(body)
    path = store._path("runs/" + forged + ".json")
    with path.open("xb") as out:
        out.write(dumps({**body, kind+"_id": forged}).encode())
    with sqlite3.connect(store._path(kind+"s.sqlite")) as db:
        db.execute("INSERT INTO "+kind+"s VALUES (?,?)", (forged, body["as_of"]))
    return forged


def test_reject_false_discovery_before_registering_screen(sample):
    ws, screen, signal = sample
    before = set(ws._path("runs").iterdir())
    origin = screen["discovery"]
    assert ws.run({**screen["request"], "discovery": origin}).to_dict()["data"]["screen_id"] == screen["screen_id"]
    for change in ({"signal_id": "0"*64}, {"mode": "mean_reversion"}, {"dataset_id": "0"*64},
                   {"scoring_state": "fabricated"}, {"run_ids": ["f"*64]}, {"operation": []},
                   {"operation": "from-runs", "run_ids": ["f"*64]}, {"operation": "from-pairs", "pair_run_id": "e"*64}):
        with pytest.raises(ValueError, match="discovery"):
            ws.run({"signal_id": signal["signal_id"], "discovery": {**origin, **change}})
    assert set(ws._path("runs").iterdir()) == before


def test_index_and_rehash_do_not_authorize_tampered_screen_or_coerced_flags(sample, tmp_path):
    ws, screen, signal = sample
    for change in ({"discovery": {**screen["discovery"], "dataset_id": "0"*64}},
                   {"request": {**screen["request"], "signal_id": "0"*64}},
                   {"trading_approved": 0}, {"usable_for_portfolio": 1}):
        forged = _inject(ws, {**screen, **change}, "screen")
        with pytest.raises(ValueError, match="deterministic replay"):
            ResearchScreenWorkspace(tmp_path).load(forged)
    forged = _inject(ws.signals, {**signal, "trading_approved": 0}, "signal")
    with pytest.raises(ValueError, match="deterministic replay"):
        ResearchScreenWorkspace(tmp_path).signals.load(forged)
    assert ResearchScreenWorkspace(tmp_path).load(screen["screen_id"]) == screen
