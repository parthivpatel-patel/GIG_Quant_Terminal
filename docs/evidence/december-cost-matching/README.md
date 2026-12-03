Matching-stage CPU evidence
===========================

`benchmark.json` compares the published quadratic matcher at the stated source
commit with the candidate module identified by SHA-256. Each side contains
1,000 authored synthetic records sharing one price, size, instrument and time;
every match must remain ambiguous. Three wall-clock repetitions and a separate
Python allocator trace are recorded. The candidate also processes the full
5,000-by-5,000 admitted matching limit. No observed execution data is used.

The replacement groups exact instrument/Decimal price/size keys, finds inclusive
time ranges by binary search, and counts overlapping claims with interval
differences. An ambiguous fill still blocks another fill's claim on a shared
print. Matching requires O(P log P + F log P) work and O(P + F) storage instead
of materializing up to F*P candidate links. Print order and input objects are
preserved. Evidence classification, report shape, risk and brokerage controls
are unchanged.

This measurement covers matching only. Participation calculations still scan
prints and complete report/HTTP latency is not measured. It establishes neither
a universal performance guarantee nor economic usefulness. The correctness
suite uses a separate brute-force oracle, randomized/permuted inputs, inclusive
boundaries, shared ambiguous claims and the full admission limit.

The measured module hash refers to the pinned candidate source commit. A later
admission repair rejects padded/control-character source identities and malformed
evidence classes; it changes module bytes while preserving the measured matching
function. Its separate SHA-256 is recorded without altering the measurements.
