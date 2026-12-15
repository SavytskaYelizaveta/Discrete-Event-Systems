"""Tests for the piecewise-exponential arrival generator."""
from datetime import datetime
import random
import unittest
from generators.demand_generator import generate_area_arrivals, next_rate_change


class ExponentialArrivalTests(unittest.TestCase):
    def test_next_rate_boundaries(self):
        self.assertEqual(next_rate_change(datetime(2026, 10, 30, 8)),
                         datetime(2026, 10, 30, 10))
        self.assertEqual(next_rate_change(datetime(2026, 10, 30, 20)),
                         datetime(2026, 10, 31, 7))

    def test_reproducibility_and_bounds(self):
        start = datetime(2026, 10, 30, 8)
        a = generate_area_arrivals(random.Random(42), 'residential', start, 720)
        b = generate_area_arrivals(random.Random(42), 'residential', start, 720)
        self.assertEqual(a, b)
        self.assertTrue(all(0 <= t < 720 for t in a))
        self.assertEqual(a, sorted(a))

    def test_rate_variation_over_many_seeds(self):
        # Six-hour midday and four-hour evening, each with its own Poisson rate.
        start = datetime(2026, 10, 30, 10)
        midday, evening = 0, 0
        for seed in range(100):
            times = generate_area_arrivals(random.Random(seed), 'centre', start, 600)
            midday += sum(t < 360 for t in times)
            evening += sum(t >= 360 for t in times)
        self.assertAlmostEqual(midday / 100, 24 * 6, delta=10)
        self.assertAlmostEqual(evening / 100, 32 * 4, delta=10)


if __name__ == '__main__':
    unittest.main()
