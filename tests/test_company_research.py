"""Company briefs and peer comparisons: exact arithmetic, disputes, cutoffs and replay."""
from __future__ import annotations

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from gig.service.financial_workspace import FinancialIntelligenceWorkspace

T = [f"2026-12-0{day}T12:00:00Z" for day in range(1, 8)]


def table(years, **items):
    rows = "\n".join(f"{name.replace('_', ' ')} | {' | '.join(values)}" for name, values in items.items())
    return f"Summary statements in millions of USD\nItem | {' | '.join(years)}\n{rows}\n"


class CompanyResearchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = FinancialIntelligenceWorkspace(Path(temporary.name))
        self.time = T[0]
        self.workspace.corpus.clock = lambda: self.time

    def run_(self, **payload):
        return self.workspace.run(payload).to_dict()["data"]

    def admit(self, source, text, at=T[0]):
        self.time = at
        return self.run_(operation="admit-authored", source_id=source, title=source, text=text, license="GIG-AUTHORED")["document_id"]

    def test_peers_are_ranked_only_where_units_agree(self):
        a = self.admit("alder", table(("FY2023", "FY2024"), Revenue=("100", "120"), Gross_profit=("40", "54"), Net_income=("10", "6"),
                                      Total_equity=("50", "60"), Total_liabilities=("50", "90")))
        b = self.admit("birch", table(("FY2023", "FY2024"), Revenue=("200", "210"), Gross_profit=("60", "63"), Net_income=("20", "21"),
                                      Total_equity=("80", "84")), T[1])
        c = self.admit("cedar", "Item | FY2024\nRevenue | 900\nGross profit | 450\n", T[2])
        companies = [{"company": name, "document_ids": [i]} for name, i in (("Alder", a), ("Birch", b), ("Cedar", c))]
        data = self.run_(operation="peer-comparison", companies=companies, period="FY2024", as_of=T[3])
        rows = {row["metric"]: row for row in data["rows"]}
        margins = {v["company"]: (v["value"], v["rank"], v["difference_from_median"]) for v in rows["gross_margin"]["values"]}
        self.assertEqual({k: (Decimal(v[0]), v[1], Decimal(v[2])) for k, v in margins.items()},
                         {"Cedar": (Decimal(".5"), 1, Decimal(".05")), "Alder": (Decimal(".45"), 2, 0), "Birch": (Decimal(".3"), 3, Decimal("-.15"))})
        self.assertEqual(rows["revenue"]["state"], "UNITS_DIFFER")
        self.assertIsNone(rows["revenue"]["median"])
        growth = {v["company"]: Decimal(v["value"]) for v in rows["revenue_growth"]["values"]}
        self.assertEqual(growth, {"Alder": Decimal(".2"), "Birch": Decimal(".05")})
        self.assertEqual(rows["revenue_growth"]["missing"], ["Cedar"])
        self.assertEqual(rows["liabilities_to_equity"]["state"], "TOO_FEW_VALUES")
        self.assertTrue(all(c["label_found_in_documents"] for c in data["companies"]))
        citation = rows["gross_margin"]["values"][0]["citations"][0]
        raw = self.workspace.corpus.original_bytes(citation["document_id"])
        self.assertEqual(raw[citation["source_start"]:citation["source_end"]], b"Gross profit | 450")
        again = self.run_(operation="research-replay", record_id=data["record_id"])
        self.assertEqual((again["rows"], again["replay_state"]), (data["rows"], "REPRODUCED_FROM_PINNED_INPUTS"))
        self.assertFalse(data["trading_approved"])

    def test_peer_requests_outside_the_contract_are_refused(self):
        a = self.admit("alder", table(("FY2024",), Revenue=("120",)))
        b = self.admit("birch", table(("FY2024",), Revenue=("130",)), T[2])
        pair = [{"company": "Alder", "document_ids": [a]}, {"company": "Birch", "document_ids": [b]}]
        for change, message in (({"as_of": T[1]}, "knowledge cutoff"), ({"period": "2024"}, "period must"),
                                ({"companies": [pair[0], {**pair[1], "company": "ALDER"}]}, "distinct"),
                                ({"companies": [pair[0], {**pair[1], "document_ids": [a]}]}, "only one company")):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.run_(**{"operation": "peer-comparison", "companies": pair, "period": "FY2024", "as_of": T[3], **change})

    def test_brief_scores_guidance_flags_problems_and_feeds_an_investigation(self):
        call = self.admit("maple-call", "Maple earnings call\nJane Doe - Chief Executive Officer: "
                                        "We expect full-year 2025 revenue growth of 8% to 10%. "
                                        "We expect full-year 2026 operating margin of 12% to 14%.\n")
        report = self.admit("maple-fy2025", table(
            ("FY2024", "FY2025"), Revenue=("100", "105"), Operating_income=("15", "10"), Net_income=("9", "8"),
            Operating_cash_flow=("12", "3"), Capital_expenditures=("(4)", "(9)"), Total_liabilities=("50", "80"), Total_equity=("50", "50"))
            + "NYSE:MAPL supplies NASDAQ:OAKS.\nThe company announced a dividend.\n", T[1])
        restated = self.admit("maple-restated", table(("FY2024",), Revenue=("98",)), T[2])
        data = self.run_(operation="company-brief", company="Maple", document_ids=[call, report], as_of=T[3], symbol="NYSE:MAPL")
        guided = {row["year"]: row for row in data["guidance_outcomes"]}
        self.assertEqual((guided["2025"]["state"], Decimal(guided["2025"]["reported_pct"]), Decimal(guided["2025"]["outside_by_pp"])),
                         ("BELOW_RANGE", 5, 3))
        self.assertTrue(guided["2025"]["guidance_admitted_first"])
        self.assertEqual(guided["2026"]["state"], "NOT_REPORTED")
        self.assertEqual({f["flag"] for f in data["flags"] if f["period"] == "FY2025"},
                         {"EARNINGS_ABOVE_OPERATING_CASH_FLOW", "NEGATIVE_FREE_CASH_FLOW", "OPERATING_MARGIN_FELL", "LEVERAGE_ROSE",
                          "REPORTED_BELOW_GUIDANCE"})
        self.assertFalse([f for f in data["flags"] if f["period"] == "FY2024"])
        self.assertEqual([r["customer_mention"] for r in data["supply_links"]], ["NASDAQ:OAKS"])
        self.assertIn("full-year 2026 operating margin", data["suggested_questions"])
        found = self.run_(operation="investigate", title="Maple follow-up", questions=data["suggested_questions"], as_of=T[3])
        self.assertGreater(found["answered"], 0)

        disputed = self.run_(operation="company-brief", company="Maple", document_ids=[call, report, restated], as_of=T[3])
        self.assertEqual([(d["item"], d["period"]) for d in disputed["disputed_values"]], [("revenue", "FY2024")])
        metrics = {(h["metric"], v["period"]) for h in disputed["history"] for v in h["values"]}
        self.assertNotIn(("revenue_growth", "FY2025"), metrics)
        self.assertNotIn(("operating_margin", "FY2024"), metrics)
        self.assertEqual(disputed["guidance_outcomes"][0]["state"], "NOT_REPORTED")
        # A later revision must not change what a saved brief replays.
        self.admit("maple-fy2025", table(("FY2025",), Revenue=("1",)), T[4])
        again = self.run_(operation="research-replay", record_id=data["record_id"])
        self.assertEqual(again["guidance_outcomes"], data["guidance_outcomes"])


if __name__ == "__main__":
    unittest.main()
