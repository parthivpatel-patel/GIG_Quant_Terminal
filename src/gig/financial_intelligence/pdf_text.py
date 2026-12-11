"""Admit authored PDF text layers with original page-content byte ranges."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

NORMALIZATION = "GIG_AUTHORED_PDF_PAGE_TEXT_V1"
MAX_BYTES = 48 * 1024
_slots = threading.BoundedSemaphore(2)


def pdf_document(payload):
    required = {"source_id", "title", "license", "pdf_base64"}
    if (not isinstance(payload, dict) or set(payload) != required or payload["license"] != "GIG-AUTHORED"
            or not isinstance(payload["source_id"], str) or not re.fullmatch(r"[a-z0-9_-]{1,80}", payload["source_id"])
            or not isinstance(payload["title"], str) or not 1 <= len(payload["title"].strip()) <= 256
            or not isinstance(payload["pdf_base64"], str) or not 1 <= len(payload["pdf_base64"]) <= 65536):
        raise ValueError("bounded PDF and explicit authorship attestation required")
    try:
        raw = base64.b64decode(payload["pdf_base64"], validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("invalid base64 PDF") from None
    if not raw.startswith(b"%PDF-") or len(raw) > MAX_BYTES:
        raise ValueError("bounded original PDF bytes required")
    if not _slots.acquire(blocking=False):
        raise ValueError("PDF reader capacity is occupied")
    try:
        process = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("pdf_worker.py"))], input=raw,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6, check=False,
                                 env={"LC_ALL": "C.UTF-8"}, close_fds=True)
        if process.returncode or len(process.stdout) > 256*1024:
            raise ValueError("PDF requires supported unencrypted, uncompressed text pages")
        result = json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError("PDF reader exceeded its resource budget") from None
    finally:
        _slots.release()
    metadata = {"namespace": "CALLER_AUTHORED_PDF", "title": payload["title"], "source_url": "urn:gig:authored-pdf:"+payload["source_id"],
                "license": "GIG-AUTHORED", "license_note": "Caller attests authorship. Rights and issuer identity remain unverified.",
                "source_acquired_at": None, "publication_time": None, "publication_state": "UNKNOWN",
                "classification": "SYNTHETIC", "normalization": NORMALIZATION, "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "extractor": "pypdf", "extractor_version": result["version"], "page_count": len(result["passages"]),
                "text_scope": "TEXT_LAYER_ONLY_READING_ORDER_AND_VISUAL_APPEARANCE_UNVERIFIED"}
    return raw, metadata, result["passages"]
