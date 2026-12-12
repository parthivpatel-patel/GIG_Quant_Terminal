"""Bounded POSIX loopback crash/restart acceptance for an independently installed wheel.

Uses authored synthetic XML and text only. The output directory must be new. No provider,
broker, public listener, external proxy, schema or production state is accessed.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

XML = '''<x:xbrl xmlns:x="http://www.xbrl.org/2003/instance" xmlns:g="urn:gig:authored" xmlns:i="urn:gig:declared-unit" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<x:context id="c"><x:entity><x:identifier scheme="urn:gig:authored">Authored entity</x:identifier></x:entity><x:period><x:instant>2024-12-31</x:instant></x:period></x:context>
<x:unit id="u"><x:measure>i:USD</x:measure></x:unit>
<g:Amount contextRef="c" unitRef="u" decimals="2">1234.50</g:Amount>
<g:Unknown contextRef="c" unitRef="u" xsi:nil="true"/></x:xbrl>'''
CHILD = '''import socket,sys
from pathlib import Path
import gig,gig._speed,uvicorn
from gig.native import available,rolling
from gig.service.app import create_app
prefix=Path(sys.argv[1]).resolve()
assert Path(gig.__file__).is_relative_to(prefix)
assert Path(gig._speed.__file__).is_relative_to(prefix)
assert available() and rolling._library_path().is_relative_to(prefix)
server=uvicorn.Server(uvicorn.Config(create_app(state_dir=Path(sys.argv[2])),log_level="warning"))
server.run(sockets=[socket.socket(fileno=int(sys.argv[3]))])
'''


def verify(prefix: Path, out: Path, dependency_paths: list[Path]) -> dict:
    if os.name != "posix" or not prefix.is_dir():
        raise ValueError("POSIX host and existing installed-wheel directory required")
    out.mkdir(parents=True, exist_ok=False)
    state = out / "fixture-state"
    state.mkdir()
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, [prefix, *dependency_paths])),
                       GIG_BROKER_CONNECTIVITY_ENABLED="false", GIG_TRADING_AUTHORIZED="false")
    # Never let host HTTP proxy settings route even a loopback request externally.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    process = None
    starts = 0
    with (out / "server.log").open("xb") as log:
        def start():
            nonlocal process, starts
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(16)
                port = listener.getsockname()[1]
                # Pass an already-bound private socket; do not race another
                # process for a released port or bind any public interface.
                process = subprocess.Popen([sys.executable, "-c", CHILD, str(prefix), str(state), str(listener.fileno())],
                    env=environment, pass_fds=(listener.fileno(),), stdout=log, stderr=log)
            starts += 1
            base = "http://127.0.0.1:"+str(port)
            deadline = time.monotonic()+20
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("installed fixture server failed to start; inspect server.log")
                try:
                    with opener.open(base+"/healthz", timeout=.25) as response:
                        if response.status == 200:
                            return base
                except (OSError, urllib.error.URLError):
                    time.sleep(.05)
            raise RuntimeError("installed fixture server health deadline exceeded")

        def post(base, body):
            request = urllib.request.Request(base+"/api/v1/workspace/financial-intelligence",
                data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            with opener.open(request, timeout=10) as response:
                result = json.load(response)
            if result["state"] != "AVAILABLE":
                raise AssertionError("expected an available authored-fixture contract")
            return result["data"]

        try:
            base = start()
            admission = {"operation": "admit-authored", "source_id": "installed-recovery-fixture",
                         "title": "GIG-authored SYNTHETIC recovery XML", "license": "GIG-AUTHORED", "text": XML}
            document = post(base, admission)
            saved = post(base, {"operation": "xbrl-instance", "document_id": document["document_id"]})
            assert [row["decimal_value"] for row in saved["rows"]] == ["1234.50", None]
            assert saved["classification"] == "SYNTHETIC" and not saved["trading_approved"]
            text = {**admission, "source_id": "installed-supply-fixture", "title": "Authored synthetic dependency trace",
                    "text": "NYSE:AAA supplies NYSE:BBB.\nNASDAQ:CCC buys from NYSE:BBB.\nNYSE:DDD may supply NYSE:AAA."}
            source = post(base, text)
            graph = post(base, {"operation": "dependency-paths", "focus": "NASDAQ:CCC", "direction": "UPSTREAM",
                                "as_of": source["metadata"]["known_at"], "document_ids": [source["document_id"]],
                                "max_hops": 3})
            assert graph["witnesses"][-1]["path"] == ["NASDAQ:CCC", "NYSE:BBB", "NYSE:AAA"]
            assert graph["metrics"]["excluded_pairs"] == 1 and not graph["trading_approved"]
            assert process is not None
            process.kill()
            process.wait(timeout=10)
            base = start()
            replay = {"operation": "research-replay", "record_id": saved["record_id"]}
            recovered = post(base, replay)
            assert recovered["record_id"] == saved["record_id"] and recovered["rows"] == saved["rows"]
            corrected = post(base, {**admission, "text": XML.replace("1234.50", "9.00")})
            assert corrected["document_id"] != document["document_id"]
            repeated = post(base, replay)
            assert repeated["record_id"] == saved["record_id"] and repeated["rows"] == saved["rows"]
            revision = post(base, {**text, "text": "NYSE:AAA does not supply NYSE:BBB."})
            assert revision["document_id"] != source["document_id"]
            original = post(base, {"operation": "research-replay", "record_id": graph["record_id"]})
            assert original["record_id"] == graph["record_id"] and original["witnesses"] == graph["witnesses"]
            assert original["rows"] == graph["rows"]
            report = {"state": "PASS", "dependency_replay_after_revision": True, "dependency_id": graph["record_id"], "installed_prefix": str(prefix), "host_process_starts": starts,
                      "sigkill_after_acknowledgment": True, "restart_replay_identical": True,
                      "later_revision_preserves_pinned_record": True, "record_id": saved["record_id"],
                      "classification": "AUTHORED_SYNTHETIC", "network_scope": "LOOPBACK_ONLY_PROXY_DISABLED",
                      "broker_connectivity_enabled": False, "orders_submitted": 0,
                      "limitations": ["POSIX host process recovery, not container or physical ARM64 acceptance",
                                      "Crash after acknowledged commit, not power loss or a mid-commit filesystem fault",
                                      "No external backup is claimed for the local fixture database"]}
            (out/"report.json").write_text(json.dumps(report, indent=2)+"\n")
            return report
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed-prefix", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--dependency-path", type=Path, action="append", default=[])
    args = parser.parse_args()
    result = verify(args.installed_prefix.resolve(), args.evidence_dir, [p.resolve() for p in args.dependency_path])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
