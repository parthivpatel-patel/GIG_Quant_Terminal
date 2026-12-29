"""The workbench form offers only settings and choices the calculators accept."""
import copy
import json
import unittest

from gig.service.calculator_inputs import CHOICES, inputs
from gig.service.quant_analytics import ANALYSES, run


class InputTests(unittest.TestCase):
    def test_every_optional_setting_is_listed_with_a_default_that_can_be_sent(self):
        listed = inputs()
        json.dumps(listed, allow_nan=False)
        for key, analysis in ANALYSES.items():
            self.assertEqual(set(listed.get(key, {}).get("optional", {})), set(analysis.optional), key)

    def test_sending_a_default_gives_the_same_answer_as_leaving_it_out(self):
        for key, entry in inputs().items():
            example = ANALYSES[key].example
            extra = {name: value for name, value in entry.get("optional", {}).items() if name not in example and value is not None}
            if extra:
                with self.subTest(key):
                    self.assertEqual(json.dumps(run(key, {**example, **extra}), sort_keys=True), json.dumps(run(key, example), sort_keys=True))

    def test_choices_name_real_settings_and_an_unlisted_one_is_refused(self):
        for key, settings in CHOICES.items():
            for name, options in settings.items():
                with self.subTest(calculator=key, setting=name):
                    request = copy.deepcopy(ANALYSES[key].example)
                    field, _, column = name.partition(".")
                    current = request[field][0][column] if column else request.get(field, inputs()[key].get("optional", {}).get(field))
                    self.assertIn(current, options)
                    if column:
                        request[field][0][column] = "UNLISTED"
                    else:
                        request[field] = "UNLISTED"
                    with self.assertRaises(ValueError):
                        run(key, request)

    def test_every_single_setting_choice_is_accepted(self):
        for key, settings in CHOICES.items():
            for name, options in settings.items():
                if "." in name or key == "lot-accounting":
                    continue
                for option in options:
                    with self.subTest(calculator=key, setting=name, option=option):
                        above = {"barrier_level": ANALYSES[key].example["spot"]*1.2} if option == "UP" else {}
                        run(key, {**ANALYSES[key].example, name: option, **above})


if __name__ == "__main__":
    unittest.main()
