"""Index attested authored grayscale PNG scans using the local English OCR model."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import re
import struct
import subprocess
import sys
import threading
import zlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

NORMALIZATION = "GIG_AUTHORED_PNG_TESSERACT_TSV_V1"
BINARY = Path("/usr/bin/tesseract")
WEIGHTS = Path("/usr/share/tesseract-ocr/5/tessdata/eng.traineddata")
_slots = threading.BoundedSemaphore(2)


def _dimensions(raw):
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or len(raw) > 32768:
        raise ValueError("bounded grayscale PNG required")
    at, stage = 8, 0
    width = height = 0
    while at + 12 <= len(raw):
        size = int.from_bytes(raw[at:at+4], "big")
        tag, content = raw[at+4:at+8], raw[at+8:at+8+size]
        end = at+size+12
        if end > len(raw) or int.from_bytes(raw[end-4:end], "big") != zlib.crc32(tag+content):
            raise ValueError("invalid PNG evidence framing")
        if tag == b"IHDR" and stage == 0 and size == 13:
            width, height, bits, color, compression, filt, interlace = struct.unpack(">IIBBBBB", content)
            if not (1 <= width <= 2000 and 1 <= height <= 2000 and width*height <= 1_000_000
                    and (bits, color, compression, filt, interlace) == (8, 0, 0, 0, 0)):
                raise ValueError("bounded noninterlaced 8-bit grayscale scan required")
            stage = 1
        elif tag == b"IDAT" and stage in (1, 2):
            stage = 2
        elif tag == b"IEND" and stage == 2 and size == 0 and end == len(raw):
            return width, height
        else:
            raise ValueError("only plain grayscale PNG raster chunks supported")
        at = end
    raise ValueError("incomplete PNG evidence")


def _lines(tsv, width, height):
    groups = {}
    words = 0
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] != "5":
            continue
        word = row["text"].strip()
        if not word:
            continue
        confidence = Decimal(row["conf"])
        x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        if not (confidence.is_finite() and 0 <= confidence <= 100 and 0 <= x < x+w <= width and 0 <= y < y+h <= height):
            raise ValueError("OCR word outside raster or confidence bounds")
        key = tuple(row[k] for k in ("page_num", "block_num", "par_num", "line_num"))
        groups.setdefault(key, []).append((word, x, y, x+w, y+h, confidence))
        words += 1
        if words > 256 or len(groups) > 32:
            raise ValueError("OCR word or line budget exceeded")
    lines = []
    for group in groups.values():
        lines.append({"text": " ".join(r[0] for r in group), "left": min(r[1] for r in group),
                      "top": min(r[2] for r in group), "right": max(r[3] for r in group),
                      "bottom": max(r[4] for r in group), "min_engine_word_score": str(min(r[5] for r in group))})
    if not lines or sum(len(r["text"])+1 for r in lines) > 4096:
        raise ValueError("bounded readable OCR text required")
    return lines


def ocr_document(payload):
    if (not isinstance(payload, dict) or set(payload) != {"source_id", "title", "license", "png_base64"}
            or payload["license"] != "GIG-AUTHORED" or not isinstance(payload["source_id"], str)
            or not re.fullmatch(r"[a-z0-9_-]{1,80}", payload["source_id"]) or not isinstance(payload["title"], str)
            or not 1 <= len(payload["title"].strip()) <= 256 or not isinstance(payload["png_base64"], str)
            or not 1 <= len(payload["png_base64"]) <= 43692):
        raise ValueError("bounded PNG and authorship attestation required")
    try:
        raw = base64.b64decode(payload["png_base64"], validate=True)
    except ValueError:
        raise ValueError("invalid base64 PNG") from None
    width, height = _dimensions(raw)
    if not BINARY.is_file() or not WEIGHTS.is_file():
        raise FileNotFoundError("offline English OCR runtime unavailable")
    if not _slots.acquire(blocking=False):
        raise ValueError("OCR reader capacity is occupied")
    try:
        if not 1 <= WEIGHTS.stat().st_size <= 32*1024*1024:
            raise ValueError("unsupported OCR model file size")
        with WEIGHTS.open("rb") as stream:
            model_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        version = subprocess.run([str(BINARY), "--version"], capture_output=True, timeout=3, check=True,
                                 env={"LC_ALL": "C.UTF-8"}).stdout.decode().splitlines()[0]
        proc = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("ocr_worker.py"))], input=raw,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=7, env={"LC_ALL": "C.UTF-8"})
        if proc.returncode or len(proc.stdout) > 65536:
            raise ValueError("OCR text extraction unavailable for supplied scan")
        lines = _lines(proc.stdout.decode("utf-8"), width, height)
    except (IndexError, KeyError, InvalidOperation, UnicodeError):
        raise ValueError("OCR runtime produced an unsupported result") from None
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        raise ValueError("OCR reader exceeded its budget or failed") from None
    finally:
        _slots.release()
    metadata = {"namespace": "CALLER_AUTHORED_PNG", "title": payload["title"], "source_url": "urn:gig:authored-scan:"+payload["source_id"],
                "license": "GIG-AUTHORED", "license_note": "Caller attests authorship of the supplied raster.",
                "source_acquired_at": None, "publication_time": None, "publication_state": "UNKNOWN",
                "classification": "SYNTHETIC", "normalization": NORMALIZATION, "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "extractor": version, "traineddata_sha256": model_hash, "language": "eng", "page_segmentation": 6,
                "width_px": width, "height_px": height, "ocr_verified_by_human": False}
    return raw, metadata, [{"text": "\n".join(r["text"] for r in lines), "ocr_lines": lines,
                            "source_start": 0, "source_end": len(raw), "source_excerpt_encoding": "BASE64", "observation_date": None}]
