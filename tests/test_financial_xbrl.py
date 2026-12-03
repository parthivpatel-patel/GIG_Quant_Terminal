"""Exact XBRL declarations, byte ranges, unsupported scopes and saved replay."""
import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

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
        self.workspace.corpus.clock = lambda: '2026-12-01T00:00:00Z'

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
                    invalid = await client.post(endpoint, json={'operation': 'xbrl-instance', 'document_id': identity, 'fetch_schema': True})
                    self.assertEqual(invalid.status_code, 422)
        finally:
            task.cancel()
