"""Private bounded worker for authored PDFs with direct uncompressed text streams."""
from __future__ import annotations

import base64
import io
import json
import re
import sys
import zlib


def extract(raw):
    import pypdf
    from pypdf.generic import IndirectObject

    if not 1 <= len(raw) <= 48 * 1024 or not raw.rstrip().endswith(b"%%EOF"):
        raise ValueError("unsupported PDF envelope")
    reader = pypdf.PdfReader(io.BytesIO(raw), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 12:
        raise ValueError("unsupported PDF page count or encryption")
    passages = []
    for number, page in enumerate(reader.pages, 1):
        resources = page["/Resources"].get_object()
        if any(k in resources for k in ("/XObject", "/Pattern", "/Shading")) or "/Annots" in page:
            raise ValueError("page requires unsupported graphics or annotations")
        reference = page.raw_get("/Contents")
        if not isinstance(reference, IndirectObject):
            raise ValueError("one indirect content stream required")
        offset = reader.xref[reference.generation][reference.idnum]
        header = rb"%d\s+%d\s+obj\s*<<([^<>]{1,256})>>\s*stream(?:\r\n|\n)" % (reference.idnum, reference.generation)
        match = re.compile(header).match(raw, offset)
        if match is None:
            raise ValueError("single page stream with direct length required")
        length = re.findall(rb"/Length\s+([0-9]{1,5})\b", match[1])
        if len(length) != 1:
            raise ValueError("one direct page stream length required")
        start = match.end()
        end = start + int(length[0])
        stream = raw[start:end]
        if not 0 < len(stream) <= 12288 or len(stream) != end-start or not re.match(rb"(?:\r\n|\n|\r)?endstream\s+endobj\b", raw[end:]):
            raise ValueError("invalid original page stream range")
        obj = reference.get_object()
        if set(obj) - {"/Filter"}:
            raise ValueError("unsupported page stream parameters")
        filters = obj.get("/Filter", [])
        filters = [filters] if isinstance(filters, str) else filters
        decoded = stream
        if filters:
            if filters not in (["/FlateDecode"], ["/ASCII85Decode", "/FlateDecode"]):
                raise ValueError("unsupported page stream filters")
            if filters[0] == "/ASCII85Decode":
                decoded = base64.a85decode(decoded.strip(), adobe=True)
            inflater = zlib.decompressobj()
            decoded = inflater.decompress(decoded, 8193)
            if not inflater.eof or inflater.unused_data or inflater.unconsumed_tail:
                raise ValueError("oversized or incomplete compressed PDF page")
        if not 0 < len(decoded) <= 8192 or not decoded.isascii() or decoded != obj.get_data():
            raise ValueError("bounded page program disagrees with parser")
        contents = page.get_contents()
        if contents is None or any(operator in (b"INLINE IMAGE", b"Do") for _, operator in contents.operations):
            raise ValueError("image-only and external content require separate evidence")
        text = page.extract_text().strip()
        if not 1 <= len(text) <= 4096 or any(ord(c) < 32 and c not in "\t\n\r" for c in text):
            raise ValueError("bounded nonempty PDF text layer required")
        passages.append({"text": text, "source_start": start, "source_end": end, "page_number": number,
                         "observation_date": None, **({"source_excerpt_encoding": "BASE64", "content_filters": list(filters)} if filters else {})})
    return {"version": pypdf.__version__, "passages": passages}


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_AS, (384*1024*1024, 384*1024*1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    sys.stdout.write(json.dumps(extract(sys.stdin.buffer.read(48*1024+1))))
