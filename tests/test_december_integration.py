"""Adversarial contracts for the recovered research integration."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from gig.financial_intelligence import research
from gig.financial_intelligence.store import FinancialCorpus
from gig.options import models
from gig.portfolio.construction import factor_neutral
from test_financial_research import T, html


class RecoveredContracts(unittest.TestCase):
    def test_investigation_replays_pinned_corpus_without_saving_new_queries(self):
        with tempfile.TemporaryDirectory() as directory:
            corpus = FinancialCorpus(Path(directory), clock=lambda: T[0])
            corpus.admit_html(html())
            saved = research.save(corpus, research.investigate(corpus, 'Pinned review', ['operating income'], T[7]))
            corpus.clock = lambda: T[2]
            later = html()
            later['source_id'] = 'authored-later-financial-report'
            later['html'] = later['html'].replace('190.5', '990.5')
            corpus.admit_html(later)
            original = corpus.search
            def pinned(*args, **kwargs):
                self.assertIs(kwargs.get('save'), False)
                self.assertTrue(kwargs.get('document_ids'))
                return original(*args, **kwargs)
            with patch.object(corpus, 'search', side_effect=pinned):
                replayed = research.replay(corpus, saved['record_id'])
            self.assertEqual(replayed['record_id'], saved['record_id'])
            self.assertEqual(replayed['findings'], saved['findings'])

    def test_investigation_rejects_nonstring_questions_before_hashing(self):
        with tempfile.TemporaryDirectory() as directory:
            for questions in [[{}], [[]], [1], [True]]:
                with self.assertRaises(ValueError):
                    research.investigate(FinancialCorpus(Path(directory)), 'Bad', questions, T[1])

    def test_sabr_never_publishes_a_nonconverged_fit(self):
        failed = SimpleNamespace(x=np.array([.3, -.2, .6]), cost=.001, success=False,
                                 status=0, message='evaluation budget', nfev=500)
        with patch('gig.options.models.least_squares', return_value=failed), self.assertRaisesRegex(ValueError, 'converg'):
            models.fit_sabr(100., [90., 100., 110.], [.2, .18, .19], 1.)

    def test_factor_neutral_enforces_actual_asset_dimension_bound(self):
        with self.assertRaises(ValueError):
            factor_neutral(np.eye(65), [[(-1.)**i] for i in range(65)])
