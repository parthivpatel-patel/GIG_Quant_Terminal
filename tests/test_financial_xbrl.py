"""Exact XBRL declarations, byte ranges, unsupported scopes and saved replay."""
import asyncio
import hashlib
import tempfile
import unittest
from decimal import localcontext
from pathlib import Path
from unittest.mock import patch

import httpx
import pandas as pd

from gig.financial_intelligence import research
from gig.financial_intelligence.xbrl import instance
from gig.service.app import create_app
from gig.service.financial_workspace import FinancialIntelligenceWorkspace

XML = '''<?xml version="1.0" encoding="UTF-8"?>
<x:xbrl xmlns:x="http://www.xbrl.org/2003/instance" xmlns:g="urn:gig:authored:taxonomy" xmlns:i="http://www.xbrl.org/2003/iso4217" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<x:context id="c"><x:entity><x:identifier scheme="urn:gig:authored">Authored Δ Entity</x:identifier></x:entity><x:period><x:startDate>2024-01-01</x:startDate><x:endDate>2024-12-31</x:endDate></x:period></x:context>
<x:unit id="USD"><x:measure>i:USD</x:measure></x:unit>
<g:Revenue contextRef="c" unitRef="USD" decimals="2">1234.50</g:Revenue>
<g:Income contextRef="c" unitRef="USD" decimals="2">-10.05</g:Income>
<g:Missing contextRef="c" unitRef="USD" xsi:nil="true"/></x:xbrl>'''


def authored(text=XML):
    return {'operation': 'admit-authored', 'source_id': 'xbrl-declarations',
            'title': 'GIG-authored SYNTHETIC XBRL declarations', 'license': 'GIG-AUTHORED', 'text': text}


class XBRLTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.workspace = FinancialIntelligenceWorkspace(self.root)
        clock = iter(f'2026-12-01T00:00:{second:02d}Z' for second in range(60))
        self.workspace.corpus.clock = lambda: next(clock)

    def admitted(self, text=XML):
        return self.workspace.run(authored(text)).to_dict()['data']['document_id']

    def test_exact_values_units_periods_and_original_utf8_elements_including_nil(self):
        identity = self.admitted()
        result = instance(self.workspace.corpus, identity)
        self.assertEqual([f['decimal_value'] for f in result['rows']], ['1234.50', '-10.05', None])
        self.assertEqual(result['units']['USD']['declaration'], '{http://www.xbrl.org/2003/iso4217}USD')
        self.assertEqual(result['contexts']['c']['declaration']['period']['end_date'], '2024-12-31')
        raw = XML.encode()
        for fact in result['rows']:
            citation = fact['citation']
            quote = raw[citation['source_start']:citation['source_end']]
            self.assertEqual(quote.decode(), citation['source_excerpt'])
            self.assertEqual(hashlib.sha256(quote).hexdigest(), citation['quoted_bytes_sha256'])
        self.assertTrue(result['rows'][-1]['citation']['source_excerpt'].endswith('/>'))
        self.assertNotIn('</x:xbrl>', result['rows'][-1]['citation']['source_excerpt'])
        self.assertEqual(result['rows'][-1]['value_state'], 'UNAVAILABLE_DECLARED_NIL')
        self.assertEqual(result['classification'], 'SYNTHETIC')
        self.assertFalse(result['trading_approved'])
        self.assertEqual(result['content_truth_state'], 'UNKNOWN')

    def test_saved_replay_is_pinned_after_restart_later_revision_and_clock_change(self):
        identity = self.admitted()
        record = self.workspace.run({'operation': 'xbrl-instance', 'document_id': identity}).to_dict()['data']
        self.workspace.corpus.clock = lambda: '2026-12-02T00:00:00Z'
        self.admitted(XML.replace('1234.50', '9.00'))
        restarted = FinancialIntelligenceWorkspace(self.root)
        replay = restarted.run({'operation': 'research-replay', 'record_id': record['record_id']}).to_dict()['data']
        self.assertEqual(replay['record_id'], record['record_id'])
        self.assertEqual(replay['rows'], record['rows'])
        self.assertEqual(replay['known_at'], record['known_at'])

    def saved(self, text, source_id):
        payload = {**authored(text), 'source_id': source_id}
        identity = self.workspace.run(payload).to_dict()['data']['document_id']
        return self.workspace.run({'operation': 'xbrl-instance', 'document_id': identity}).to_dict()['data']

    def compared(self, before, after):
        return self.workspace.run({'operation': 'xbrl-compare', 'base_record_id': before['record_id'],
                                   'comparison_record_id': after['record_id']}).to_dict()['data']

    def period_request(self, before, after, **updates):
        return {"operation": "xbrl-period-change", "base_record_id": before["record_id"],
                "comparison_record_id": after["record_id"], "base_context_id": "c",
                "comparison_context_id": "c", "as_of": after["known_at"], **updates}

    def test_signed_ratio_bounds_replay_and_remain_bound_to_xml(self):
        from fractions import Fraction

        def read(value):
            return Fraction(int(value["numerator"]), int(value["denominator"]))

        before = self.saved(XML, "before")
        later = XML.replace("2024-", "2025-").replace("1234.50", "1300.00")
        after = self.saved(later, "after")
        selection = {"numerator": "urn:gig:authored:taxonomy}Income", "denominator": "urn:gig:authored:taxonomy}Revenue",
                     "unit": "{http://www.xbrl.org/2003/iso4217}USD"}
        with localcontext() as ctx:
            ctx.prec = 2
            result = self.workspace.run(self.period_request(before, after, ratio=selection)).to_dict()["data"]
        ratio = result["ratio_change"]
        self.assertEqual(ratio["direction"], "INCREASE")
        self.assertEqual(read(ratio["base"]["low"]), Fraction(-10055, 1234495))
        self.assertEqual(read(ratio["base"]["high"]), Fraction(-10045, 1234505))
        self.assertEqual(read(ratio["change_bps"]["low"]),
                         10000 * (Fraction(-10055, 1299995) - Fraction(-10045, 1234505)))
        for key, index in ratio["operand_rows"].items():
            row = result["rows"][index]
            self.assertEqual(row["concept"], selection[key])
            for side, source in (("base", XML), ("comparison", later)):
                ref = row[side][0]["citation"]
                self.assertEqual(source.encode()[ref["source_start"]:ref["source_end"]].decode(), ref["source_excerpt"])
        self.assertEqual(result["financial_truth_state"], "UNKNOWN")
        self.assertFalse(result["trading_approved"])
        replayed = FinancialIntelligenceWorkspace(self.root).run({
            "operation": "research-replay", "record_id": result["record_id"]}).to_dict()["data"]
        self.assertEqual(replayed["ratio_change"], ratio)
        for bad in (None, [], {}, {**selection, "denominator": selection["numerator"]}, {**selection, "unit": True}):
            with self.assertRaises(ValueError):
                self.workspace.run(self.period_request(before, after, ratio=bad))

    def test_ratio_refuses_unidentified_comparisons_and_rounding_overclaims(self):
        selection = {"numerator": "urn:gig:authored:taxonomy}Income", "denominator": "urn:gig:authored:taxonomy}Revenue",
                     "unit": "{http://www.xbrl.org/2003/iso4217}USD"}
        before = self.saved(XML, "before")
        later = XML.replace("2024-", "2025-")
        for i, (sample, reason) in enumerate((
                (later.replace('decimals="2"', ''), "UNKNOWN_DECLARED_DECIMALS"),
                (later.replace('decimals="2">1234.50', 'decimals="-4">1234.50'), "DENOMINATOR_NOT_STRICTLY_POSITIVE"),
                (later.replace('-10.05', '').replace('<g:Income ', '<g:Income xsi:nil="true" '), "UNAVAILABLE_DECLARED_NIL"),
                (later.replace("i:USD", "i:GBP"), "UNAVAILABLE_NO_MATCHING_DECLARATION"),
                (later.replace('</x:xbrl>', '<g:Income contextRef="c" unitRef="USD" decimals="2">0</g:Income></x:xbrl>'),
                 "UNAVAILABLE_AMBIGUOUS_DECLARATIONS"))):
            after = self.saved(sample, "sample-"+str(i))
            ratio = self.workspace.run(self.period_request(before, after, ratio=selection)).to_dict()["data"]["ratio_change"]
            self.assertEqual((ratio["reason"], ratio["direction"], ratio["change_bps"]), (reason, "UNKNOWN", None))
        for accuracy, direction in (("2", "INDETERMINATE"), ("INF", "UNCHANGED")):
            first = self.saved(XML.replace('decimals="2"', f'decimals="{accuracy}"'), "first-"+accuracy.lower())
            second = self.saved(later.replace('decimals="2"', f'decimals="{accuracy}"'), "second-"+accuracy.lower())
            ratio = self.workspace.run(self.period_request(first, second, ratio=selection)).to_dict()["data"]["ratio_change"]
            self.assertEqual(ratio["direction"], direction)

    def test_consecutive_periods_replay_original_citations_and_exact_rates(self):
        first = self.saved(XML, "annual-before")
        second_xml = XML.replace("2024-", "2025-").replace("1234.50", "1246.845")
        second = self.saved(second_xml, "annual-after")
        request = self.period_request(first, second)
        with localcontext() as ctx:
            ctx.prec = 2
            result = self.workspace.run(request).to_dict()["data"]
        rows = {row["concept"].split("}")[-1]: row for row in result["rows"]}
        self.assertEqual((result["calendar_months"], result["comparable_count"]), (12, 2))
        self.assertEqual(rows["Revenue"]["delta"], "12.345")
        self.assertEqual(rows["Revenue"]["relative_change"], {"numerator": "1", "denominator": "100"})
        self.assertEqual(rows["Income"]["relative_change_state"], "UNAVAILABLE_NONPOSITIVE_BASE")
        self.assertIsNone(rows["Missing"]["delta"])
        for key, raw in (("base", XML.encode()), ("comparison", second_xml.encode())):
            citation = rows["Revenue"][key][0]["citation"]
            self.assertEqual(hashlib.sha256(raw[citation["source_start"]:citation["source_end"]]).hexdigest(),
                             citation["quoted_bytes_sha256"])
        self.saved(second_xml.replace("1246.845", "987"), "annual-after")
        reopened = FinancialIntelligenceWorkspace(self.root)
        replay = reopened.run({"operation":"research-replay", "record_id": result["record_id"]}).to_dict()["data"]
        self.assertEqual((replay["rows"], replay["record_id"]), (result["rows"], result["record_id"]))
        self.assertFalse(result["trading_approved"])
        self.assertIsNone(result["filed_at"])

    def test_rejects_lookahead_entity_switch_gaps_and_noncomparable_spans(self):
        first = self.saved(XML, "base")
        second = self.saved(XML.replace("2024-", "2025-"), "next")
        self.assertRaises(ValueError, self.workspace.run, self.period_request(first, second, as_of="2020-01-01T00:00:00Z"))
        # The same source cutoff rejects even a one-nanosecond move before acquisition.
        from gig.timestamps import aware_timestamp
        cutoff = aware_timestamp(second["known_at"]) - pd.Timedelta(nanoseconds=1)
        with self.assertRaises(ValueError):
            self.workspace.run(self.period_request(first, second, as_of=cutoff.isoformat()))
        for name, text in (("gap", XML.replace("2024-", "2026-")),
                           ("partial", XML.replace("2024-", "2025-").replace("01-01", "01-02")),
                           ("half", XML.replace("2024-", "2025-").replace("12-31","06-30")),
                           ("entity", XML.replace("2024-", "2025-").replace("Authored Δ Entity", "Another Entity"))):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.workspace.run(self.period_request(first, self.saved(text, name)))

    def test_later_cutoff_does_not_promote_forward_dated_declarations(self):
        first = self.saved(XML.replace("2024-", "2025-"), "previous")
        forecast = self.saved(XML.replace("2024-", "2026-"), "not-yet-ended")
        for as_of in ("2026-12-31T23:59:59Z", "2027-01-15T00:00:00Z"):
            with self.subTest(as_of=as_of), self.assertRaisesRegex(ValueError, "first became known"):
                self.workspace.run(self.period_request(first, forecast, as_of=as_of))

    def test_equivalent_context_alias_cannot_bypass_duplicate_detection(self):
        first = self.saved(XML, "base")
        start, end = XML.index('<x:context id="c">'), XML.index("</x:context>") + len("</x:context>")
        alias = XML[start:end].replace('id="c"', 'id="alias"')
        second = XML.replace("</x:context>", "</x:context>" + alias).replace("2024-", "2025-")
        second = second.replace("</x:xbrl>", '<g:Revenue contextRef="alias" unitRef="USD">900</g:Revenue></x:xbrl>')
        report = self.workspace.run(self.period_request(first, self.saved(second, "alias"))).to_dict()["data"]
        revenue = next(row for row in report["rows"] if row["concept"].endswith("}Revenue"))
        self.assertEqual(revenue["delta_state"], "UNAVAILABLE_AMBIGUOUS_DECLARATIONS")
        self.assertEqual(len(revenue["comparison"]), 2)
        self.assertIsNone(revenue["relative_change"])

    def test_comparison_matches_semantic_ids_and_returns_exact_wide_deltas_even_in_low_precision(self):
        before = self.saved(XML.replace('1234.50', '9'*34), 'base')
        self.workspace.corpus.clock = lambda: '2026-12-02T00:00:00Z'
        xml = (XML.replace('1234.50', '-0.'+'0'*17+'1').replace('id="c"', 'id="ctx"').replace('contextRef="c"', 'contextRef="ctx"')
               .replace('id="USD"', 'id="money"').replace('unitRef="USD"', 'unitRef="money"')
               .replace('xmlns:g=', 'xmlns:other=').replace('<g:', '<other:').replace('</g:', '</other:'))
        after = self.saved(xml, 'comparison')
        with localcontext() as ctx:
            ctx.prec = 5
            report = self.compared(before, after)
        rows = {r['concept'].split('}')[-1]: r for r in report['rows']}
        self.assertEqual(rows['Revenue']['delta'], '-'+('9'*34)+'.'+('0'*17)+'1')
        self.assertEqual(rows['Income']['delta'], '0.00')
        self.assertEqual(rows['Missing']['delta_state'], 'UNAVAILABLE_DECLARED_NIL')
        self.assertIsNone(rows['Missing']['delta'])
        for side, parent in [('base', before), ('comparison', after)]:
            self.assertEqual(rows['Revenue'][side][0]['citation'], parent['rows'][0]['citation'])
        self.assertEqual([s['known_at'] for s in report['sources']], [before['known_at'], after['known_at']])
        self.assertEqual(report['as_of'], after['known_at'])
        self.assertEqual(report['comparable_count'], 2)
        self.assertEqual(report['classification'], 'SYNTHETIC')
        self.assertFalse(report['trading_approved'])
        self.assertEqual(report['issuer_identity_state'], 'UNKNOWN')
        self.assertEqual(report['economic_significance_state'], 'UNKNOWN')
        self.workspace.corpus.clock = lambda: '2026-12-03T00:00:00Z'
        self.saved(xml.replace('-10.05', '999'), 'comparison')
        restarted = FinancialIntelligenceWorkspace(self.root)
        replay = restarted.run({'operation': 'research-replay', 'record_id': report['record_id']}).to_dict()['data']
        self.assertEqual(replay['record_id'], report['record_id'])
        self.assertEqual(replay['rows'], report['rows'])

    def test_mismatched_semantic_keys_never_subtract_or_impute_an_absent_value(self):
        before = self.saved(XML, 'base')
        changes = [('urn:gig:authored:taxonomy', 'urn:other'), ('scheme="urn:gig:authored"', 'scheme="urn:other"'),
                   ('Authored Δ Entity', 'Different Subject'), ('2024-01-01', '2024-01-02'),
                   ('2024-12-31', '2025-01-01'), ('i:USD', 'i:EUR'),
                   ('<x:startDate>2024-01-01</x:startDate><x:endDate>2024-12-31</x:endDate>', '<x:instant>2024-12-31</x:instant>')]
        for i, (old, new) in enumerate(changes):
            with self.subTest(field=old):
                after = self.saved(XML.replace(old, new), 'other-'+str(i))
                report = self.compared(before, after)
                self.assertEqual(report['comparison_state'], 'UNAVAILABLE_NO_COMPARABLE_DECLARATIONS')
                self.assertEqual(report['unavailable_count'], 6)
                for row in report['rows']:
                    self.assertIsNone(row['delta'])
                    self.assertFalse(row['base'] and row['comparison'])
                    self.assertEqual(row['delta_state'], 'UNAVAILABLE_NO_MATCHING_DECLARATION')

    def test_relative_entity_scheme_cannot_link_two_documents(self):
        xml = XML.replace('scheme="urn:gig:authored"', 'scheme="entities"')
        before = self.saved(xml, 'base')
        after = self.saved(xml.replace('1234.50', '1200'), 'comparison')
        report = self.compared(before, after)
        self.assertEqual(report['comparable_count'], 0)
        self.assertTrue(all(row['delta_state'] == 'UNAVAILABLE_NON_ABSOLUTE_IDENTITY_NAMESPACE' for row in report['rows']))
        self.assertTrue(all(row['delta'] is None for row in report['rows']))

    def test_ambiguous_aliases_identical_values_and_conflicts_do_not_choose_a_winner(self):
        before = self.saved(XML, 'base')
        for i, numeric in enumerate(['1234.50', '20', None]):
            with self.subTest(numeric=numeric):
                same_unit = '<x:unit id="alias"><x:measure>i:USD</x:measure></x:unit>'
                fact = ('<g:Revenue contextRef="c" unitRef="alias" xsi:nil="true"/>' if numeric is None else
                        '<g:Revenue contextRef="c" unitRef="alias">'+numeric+'</g:Revenue>')
                after = self.saved(XML.replace('</x:xbrl>', same_unit+fact+'</x:xbrl>'), 'other-'+str(i))
                report = self.compared(before, after)
                revenue = next(r for r in report['rows'] if r['concept'].endswith('}Revenue'))
                self.assertEqual(len(revenue['comparison']), 2)
                self.assertEqual(revenue['delta_state'], 'UNAVAILABLE_AMBIGUOUS_DECLARATIONS')
                self.assertIsNone(revenue['delta'])

    def test_refuses_same_unknown_and_rehashed_inconsistent_parent_records_before_saving(self):
        before = self.saved(XML, 'base')
        after = self.saved(XML.replace('1234.50', '1244.50'), 'comparison')
        raw = research.load(self.workspace.corpus, after['record_id'])
        raw['rows'][0]['decimal_value'] = '123456789'
        raw['record_id'] = research.digest({k: v for k, v in raw.items() if k != 'record_id'})
        research.save(self.workspace.corpus, raw)
        statement = self.workspace.run({'operation': 'statements', 'document_id': before['document_id']}).to_dict()['data']
        with patch.object(research, 'save', side_effect=AssertionError('invalid comparison attempted to save')):
            for invalid in (before, raw, statement):
                with self.subTest(invalid=invalid['record_id']), self.assertRaises(ValueError):
                    self.compared(before, invalid)
            missing = self.workspace.run({'operation': 'xbrl-compare', 'base_record_id': before['record_id'],
                                          'comparison_record_id': '0'*64}).to_dict()
            self.assertEqual(missing['state'], 'UNAVAILABLE')

    def test_conflicts_and_nonnumeric_declarations_are_preserved_without_imputation(self):
        text = XML.replace('</x:xbrl>', '<g:Revenue contextRef="c" unitRef="USD" decimals="3">1234.500</g:Revenue>'
                           '<g:Revenue contextRef="c" unitRef="USD" decimals="0">99</g:Revenue>'
                           '<g:Note contextRef="c">Unverified narrative</g:Note></x:xbrl>')
        result = instance(self.workspace.corpus, self.admitted(text))
        self.assertEqual(result['rows'][-2]['duplicate_state'], 'DUPLICATE_SAME_VALUE')
        self.assertEqual(result['rows'][-1]['duplicate_state'], 'CONFLICTING_DECLARED_VALUES')
        self.assertEqual(len(result['unsupported_facts']), 1)
        self.assertNotIn('decimal_value', result['unsupported_facts'][0])

    def test_context_only_instance_reports_unavailable_values_without_fetching_schema(self):
        start = XML.index('<g:Revenue')
        text = XML[:start] + '<l:schemaRef xmlns:l="http://www.xbrl.org/2003/linkbase" href="https://not-fetched.invalid/schema.xsd"/></x:xbrl>'
        result = instance(self.workspace.corpus, self.admitted(text))
        self.assertEqual(result['rows'], [])
        self.assertEqual(result['numeric_values_state'], 'UNAVAILABLE_NO_DECLARED_NUMERIC_VALUES')
        self.assertEqual(result['schema_references_not_fetched'], 1)
        self.assertEqual(result['schema_validation_state'], 'UNAVAILABLE_NOT_PERFORMED')

    def test_unsafe_or_unsupported_xml_rejects_before_a_research_record_is_saved(self):
        cases = [XML.replace('<?xml version="1.0" encoding="UTF-8"?>', '<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>'),
                 XML.replace('contextRef="c"', 'contextRef="foreign"'),
                 XML.replace('unitRef="USD"', 'unitRef="foreign"'),
                 XML.replace('<x:unit id="USD">', '<x:unit id="USD"><x:divide/>'),
                 XML.replace('<x:period>', '<x:scenario/><x:period>'),
                 XML.replace('1234.50', 'NaN'), XML.replace('1234.50', '0.'+'1'*19),
                 XML.replace('decimals="2"', 'precision="2"'),
                 XML.replace('decimals="2"', 'decimals="2" scale="6"'),
                 XML.replace('2024-12-31', '2023-12-31'),
                 XML.replace('xmlns:i="http://www.xbrl.org/2003/iso4217"', ''),
                 XML.replace('xsi:nil="true"/>', 'xsi:nil="true">1</g:Missing>'),
                 XML.replace('<x:xbrl ', '<html '),
                 XML.replace('</x:xbrl>', '\n<g:Revenue contextRef="c" unitRef="USD">1</g:Revenue>'*129+'</x:xbrl>')]
        for index, text in enumerate(cases):
            with self.subTest(case=index), tempfile.TemporaryDirectory() as temporary:
                workspace = FinancialIntelligenceWorkspace(Path(temporary))
                identity = workspace.run(authored(text)).to_dict()['data']['document_id']
                with patch.object(research, 'save', side_effect=AssertionError('invalid record must not save')), self.assertRaises(ValueError):
                    workspace.run({'operation': 'xbrl-instance', 'document_id': identity})


class XBRLHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_admission_extraction_and_restart_over_existing_financial_contract(self):
        async def heartbeat():
            while True:
                await asyncio.sleep(.01)
        task = asyncio.create_task(heartbeat())
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                endpoint = '/api/v1/workspace/financial-intelligence'
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(state_dir=root)), base_url='http://test') as client:
                    admitted = await client.post(endpoint, json=authored())
                    identity = admitted.json()['data']['document_id']
                    saved = await client.post(endpoint, json={'operation': 'xbrl-instance', 'document_id': identity})
                    self.assertEqual(saved.status_code, 200, saved.text)
                    record = saved.json()['data']
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(state_dir=root)), base_url='http://test') as client:
                    replay = await client.post(endpoint, json={'operation': 'research-replay', 'record_id': record['record_id']})
                    self.assertEqual(replay.status_code, 200, replay.text)
                    self.assertEqual(replay.json()['data']['rows'], record['rows'])
                    second = await client.post(endpoint, json={**authored(XML.replace('1234.50', '1249.45')), 'source_id': 'second'})
                    second_report = await client.post(endpoint, json={'operation': 'xbrl-instance',
                                                                      'document_id': second.json()['data']['document_id']})
                    payload = {'operation': 'xbrl-compare', 'base_record_id': record['record_id'],
                               'comparison_record_id': second_report.json()['data']['record_id']}
                    compared = await client.post(endpoint, json=payload)
                    self.assertEqual(compared.status_code, 200, compared.text)
                    result = compared.json()['data']
                    self.assertEqual([r['delta'] for r in result['rows']], ['0.00', None, '14.95'])
                    invalid_comparison = await client.post(endpoint, json={**payload, 'unmatched_as_zero': True})
                    self.assertEqual(invalid_comparison.status_code, 422)
                    invalid = await client.post(endpoint, json={'operation': 'xbrl-instance', 'document_id': identity, 'fetch_schema': True})
                    self.assertEqual(invalid.status_code, 422)
        finally:
            task.cancel()
