"""Heston work admission includes Jacobian evaluations and fails before excess pricing."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from gig.options.exotics import calibrate_heston


class PricingBudgetTests(unittest.TestCase):
    def setUp(self):
        self.quotes = [{'strike': strike, 'ttm': time, 'call': True, 'price': max(100-strike, 0)+1.}
                       for time in (.25, .5, 1.) for strike in (80., 90., 100., 110., 120.)]
        self.parameters = np.array([.04, 2., .04, .5, -.3])

    def test_excess_jacobian_work_aborts_before_any_unbudgeted_option_pricing(self):
        def unbounded_solver(residual, **kwargs):
            for _ in range(362):
                residual(self.parameters)
            self.fail('total-work limit must abort the optimizer')
        with patch('gig.options.exotics.least_squares', side_effect=unbounded_solver), patch(
                'gig.options.exotics.heston', return_value={'price': 1.}) as price, self.assertRaisesRegex(
                    ValueError, 'total pricing-work budget'):
            calibrate_heston(100, self.quotes)
        self.assertEqual(price.call_count, 361*len(self.quotes))

    def test_optional_report_counts_all_work_and_keeps_legacy_result_shape(self):
        def solver(residual, **kwargs):
            for _ in range(7):
                residual(self.parameters)
            return SimpleNamespace(x=self.parameters, success=True, nfev=2)
        with patch('gig.options.exotics.least_squares', side_effect=solver), patch(
                'gig.options.exotics.heston', return_value={'price': 1.}):
            legacy = calibrate_heston(100, self.quotes)
            measured = calibrate_heston(100, self.quotes, include_work_diagnostics=True)
        report = measured.pop('pricing_work')
        self.assertEqual(measured, legacy)
        self.assertEqual(report['price_vector_evaluations'], 8)
        self.assertEqual(report['option_pricings'], 8*len(self.quotes))
        self.assertTrue(report['finite_difference_work_included'])
        self.assertEqual(legacy['iterations'], 2)
        with self.assertRaises(ValueError):
            calibrate_heston(100, self.quotes, include_work_diagnostics=1)
