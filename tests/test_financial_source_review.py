"""Pinned query/byte reviews preserve gaps, provenance and immutable restart replay."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from gig.financial_intelligence import research
from gig.financial_intelligence.store import digest
from gig.service.financial_workspace import FinancialIntelligenceWorkspace
from test_financial_research import T, html


class SourceReviewTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.workspace = FinancialIntelligenceWorkspace(self.root)
        self.workspace.corpus.clock = lambda: T[0]
        self.workspace.corpus.admit_html(html())

    def investigation(self, questions):
        return self.workspace.run({'operation': 'investigate', 'title': 'Authored fixture review',
                                   'questions': questions, 'as_of': T[7]}).to_dict()['data']

    def test_review_preserves_unanswered_questions_and_original_byte_proofs(self):
        parent = self.investigation(['operating income', 'quuxxyzunknown'])
        payload = {'operation': 'investigation-source-review', 'record_id': parent['record_id']}
        reviewed = self.workspace.run(payload).to_dict()['data']
        self.assertEqual(reviewed['review_state'], 'INCONCLUSIVE_UNANSWERED_QUESTIONS')
        self.assertEqual(reviewed['questions_with_cited_answers'], 1)
        self.assertEqual(reviewed['rows'][1]['verified_citation_count'], 0)
        self.assertEqual(reviewed['content_truth_state'], 'UNKNOWN')
        self.assertEqual(reviewed['source_authenticity_state'], 'UNKNOWN')
        self.assertIsNone(reviewed['confidence'])
        self.assertFalse(reviewed['certified'])
        self.assertFalse(reviewed['trading_approved'])
        self.assertTrue(reviewed['rows'][0]['citation_proofs'])
        for proof in reviewed['rows'][0]['citation_proofs']:
            self.assertEqual(len(proof['quoted_bytes_sha256']), 64)
            self.assertGreater(proof['source_end'], proof['source_start'])
        self.assertEqual(self.workspace.run(payload).to_dict()['data']['record_id'], reviewed['record_id'])
        original_search = self.workspace.corpus.search
        def pinned(*args, **kwargs):
            self.assertIs(kwargs.get('save'), False)
            self.assertTrue(kwargs.get('document_ids'))
            return original_search(*args, **kwargs)
        with patch.object(self.workspace.corpus, 'search', side_effect=pinned):
            replay = self.workspace.run({'operation': 'research-replay', 'record_id': reviewed['record_id']})
        self.assertEqual(replay.to_dict()['data']['record_id'], reviewed['record_id'])

    def test_future_admission_and_restart_do_not_change_review_or_refit_queries(self):
        parent = self.investigation(['operating income'])
        payload = {'operation': 'investigation-source-review', 'record_id': parent['record_id']}
        reviewed = self.workspace.run(payload).to_dict()['data']
        self.assertEqual(reviewed['review_state'], 'SOURCE_BINDINGS_VERIFIED')
        self.workspace.corpus.clock = lambda: T[2]
        revised = html()
        revised['html'] = revised['html'].replace('190.5', '990.5')
        self.workspace.corpus.admit_html(revised)
        restarted = FinancialIntelligenceWorkspace(self.root)
        replay = restarted.run({'operation': 'research-replay', 'record_id': reviewed['record_id']}).to_dict()['data']
        self.assertEqual(replay['record_id'], reviewed['record_id'])
        self.assertEqual(replay['rows'], reviewed['rows'])

    def test_tampered_foreign_and_unbounded_parents_reject_before_a_review_is_saved(self):
        parent = self.investigation(['operating income'])
        for mode in ('foreign-citation', 'too-many-findings'):
            broken = deepcopy(research.load(self.workspace.corpus, parent['record_id']))
            if mode == 'foreign-citation':
                broken['findings'][0]['citations'][0]['passage_id'] = '0'*64
            else:
                broken['findings'] *= 9
            broken.pop('record_id')
            broken['record_id'] = digest(broken)
            research.save(self.workspace.corpus, broken)
            with self.assertRaises(ValueError):
                self.workspace.run({'operation': 'investigation-source-review', 'record_id': broken['record_id']})
        self.assertEqual(FinancialIntelligenceWorkspace(Path(self.directory.name)/'absent').run(
            {'operation': 'investigation-source-review', 'record_id': '0'*64}).to_dict()['state'], 'UNAVAILABLE')
