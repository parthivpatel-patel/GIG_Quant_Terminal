"""Actual admitted quote-grid extraction, immutable replay and sparse-grid refusal."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from gig.options.analytics import black_scholes
from gig.service.calculator_journal import CalculatorJournalWorkspace
from gig.service.options_workspace import OptionsWorkspace
from test_options_workspace import AT, option_fixture, option_request


def admitted_grid(root):
    fixture = option_fixture()
    fixture['quotes'] = []
    for day in (90, 180, 360):
        expiry = (pd.Timestamp(AT)+pd.Timedelta(days=day)).isoformat()
        for strike in (80, 90, 100, 110, 120):
            price = black_scholes(100, strike, 0, 0, .2, day/365, True)['price']
            fixture['quotes'].append({'contract_id': f'AUTHORED:{day}:{strike}', 'expiry': expiry,
                'strike': strike, 'right': 'CALL', 'style': 'EUROPEAN', 'multiplier': 100,
                'bid': max(0., price-.00001), 'ask': price+.00001, 'volume': 0, 'open_interest': 0})
    options = OptionsWorkspace(root)
    options.ingest(fixture)
    result = options.run(option_request(rate=0., dividend_yield=0., positions=[])).to_dict()
    assert result['state'] == 'AVAILABLE', result
    return result['data']['run_id']


class LocalVolBindingTests(unittest.TestCase):
    def test_actual_admitted_grid_and_restart_replay_without_source_reread(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_id = admitted_grid(root)
            payload = {'operation': 'from-options', 'options_run_id': run_id, 'kind': 'dupire-local-vol', 'inputs': {}}
            result = CalculatorJournalWorkspace(root).run(payload).to_dict()['data']
            self.assertEqual(result['source']['options_input_classification'], 'SYNTHETIC')
            self.assertFalse(result['source']['local_volatility_observed'])
            self.assertFalse(result['trading_approved'])
            self.assertEqual(len(result['source']['grid_contract_ids']), 3)
            self.assertEqual(result['result']['interior_points'], 3)
            for row in result['result']['points']:
                self.assertAlmostEqual(row['local_volatility'], .2, places=5)
            with patch.object(OptionsWorkspace, 'load', side_effect=AssertionError('pinned inputs only')):
                replay = CalculatorJournalWorkspace(root).run({'operation': 'replay', 'record_id': result['record_id']})
            self.assertEqual(replay.to_dict()['data']['result'], result['result'])

    def test_sparse_shifted_duplicate_and_unavailable_grids_fail_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_id = admitted_grid(root)
            original = OptionsWorkspace(root).load(run_id)
            cases = []
            sparse = deepcopy(original)
            sparse['rows'].pop()
            cases.append(sparse)
            shifted = deepcopy(original)
            shifted['rows'][0]['log_forward_moneyness'] += 1e-12
            cases.append(shifted)
            duplicate = deepcopy(original)
            duplicate['rows'].append(duplicate['rows'][0])
            cases.append(duplicate)
            missing = deepcopy(original)
            missing['rows'][0]['implied_volatility'] = None
            cases.append(missing)
            for broken in cases:
                workspace = CalculatorJournalWorkspace(root)
                with patch.object(OptionsWorkspace, 'load', return_value=broken), self.assertRaises(ValueError):
                    workspace.run({'operation': 'from-options', 'options_run_id': run_id, 'kind': 'dupire-local-vol', 'inputs': {}})
                self.assertFalse(workspace.journal.path.exists())
            for extra in ({'inputs': {'total_variance': [[.1]]}}, {'expiry': '2026-12-01'}, {'contract_ids': []}):
                with self.assertRaises(ValueError):
                    CalculatorJournalWorkspace(root).run({'operation': 'from-options', 'options_run_id': run_id,
                                                          'kind': 'dupire-local-vol', 'inputs': {}, **extra})
