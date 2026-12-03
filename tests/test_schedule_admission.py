"""Resource budgets must be integral before a schedule or pointer is persisted."""
import tempfile
import unittest
from pathlib import Path

from gig.service.research_strategy import ResearchStrategyWorkspace


class ScheduleAdmissionTests(unittest.TestCase):
    def test_budget_coercion_is_rejected_before_any_persistence(self):
        request = {'action': 'cycle', 'cadence_seconds': 3600, 'max_ticks': 2,
                   'now': '2026-12-02T12:00:00Z', 'request': {}}
        attacks = [('cadence_seconds', '3600'), ('cadence_seconds', 60.9),
                   ('max_ticks', True), ('max_ticks', 128.9), ('max_ticks', '2'),
                   ('feedback_every_n_ticks', False), ('feedback_every_n_ticks', .9),
                   ('feedback_every_n_ticks', '0')]
        for field, invalid in attacks:
            with self.subTest(field=field, invalid=invalid), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaisesRegex(ValueError, field):
                    ResearchStrategyWorkspace(root).schedule({**request, field: invalid})
                self.assertEqual(list(root.rglob('*.json')), [])
        for invalid in (True, '5', 1.9):
            with self.subTest(horizon=invalid), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaisesRegex(ValueError, 'horizon_bars'):
                    ResearchStrategyWorkspace(root).schedule({**request, 'exit_eval': True,
                        'stop_loss_pct': '.1', 'take_profit_pct': '.2', 'horizon_bars': invalid})
                self.assertEqual(list(root.rglob('*.json')), [])

    def test_integral_boundaries_keep_the_exact_declared_budget(self):
        for cadence, maximum in [(60, 1), (86400, 128)]:
            with tempfile.TemporaryDirectory() as directory:
                workspace = ResearchStrategyWorkspace(Path(directory))
                response = workspace.schedule({'action': 'cycle', 'cadence_seconds': cadence, 'max_ticks': maximum,
                    'now': '2026-12-02T12:00:00Z', 'request': {}}).to_dict()
                self.assertEqual(response['state'], 'AVAILABLE', response)
                plan = workspace.load_schedule_state(response['data']['schedule_id'])
                self.assertEqual(plan['cadence_seconds'], cadence)
                self.assertEqual(plan['max_ticks'], maximum)
