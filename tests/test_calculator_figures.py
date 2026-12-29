"""Every declared figure names keys the calculator really returns."""
import unittest

from gig.service.calculator_figures import figures
from gig.service.quant_analytics import ANALYSES, run


def finite(value):
    return value is None or isinstance(value, (int, float)) or (isinstance(value, str) and float(value) is not None)


class FigureTests(unittest.TestCase):
    def test_each_figure_reads_existing_numbers_of_matching_length(self):
        for kind, figure in figures().items():
            with self.subTest(kind):
                self.assertIn(kind, ANALYSES)
                self.assertIn(figure["shape"], {"bar", "line", "paths", "correlation"})
                example = ANALYSES[kind].example
                result = run(kind, example)

                def look(key, result=result, example=example):
                    return example[key[7:]] if key.startswith("inputs.") else result[key]

                keys = [key for key, _ in figure["y"]]
                if figure["shape"] in {"paths", "correlation"}:
                    matrix = result[keys[0]]
                    self.assertEqual(len({len(row) for row in matrix}), 1)
                    continue
                if "rows" in figure:
                    rows = result[figure["rows"]]
                    if isinstance(rows, dict):
                        rows = [{"key": key, "value": value} for key, value in rows.items()]
                    self.assertTrue(rows)
                    for row in rows:
                        self.assertTrue(all(finite(row[key]) for key in keys))
                        for part in figure.get("x", keys[0]).split("+"):
                            self.assertIn(part, row)
                        if "split" in figure:
                            self.assertIn(figure["split"], row)
                    continue
                lists = [look(key) for key in keys+([figure["x"]] if "x" in figure else [])]
                self.assertEqual(len({len(values) for values in lists}), 1)
                self.assertTrue(all(finite(value) for values in lists for value in values))


if __name__ == "__main__":
    unittest.main()
