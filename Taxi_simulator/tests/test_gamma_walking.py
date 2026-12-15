"""Regression tests for distance-based Gamma-distributed passenger walking."""
import random
import unittest

from simulation.simulator import TaxiSimulator
from simulation.utils import CityGraph


def make_sim(*, congestion=True, stochastic=True, shape=16, seed=42):
    graph = CityGraph()
    graph.add_node('A', 0, 0)
    graph.add_node('B', 1, 0)
    graph.add_edge('A', 'B', 0.5, congestion=4)
    sim = TaxiSimulator(graph, [('S', 'B', 1)], fleet_size=1,
                        enable_congestion=congestion, stochastic_walking=stochastic,
                        walking_shape=shape, seed=seed, enable_rebalance=False,
                        max_walk_minutes=100, distance_choice_enabled=False)
    sim.add_demand([{'id':'P1', 'origin':'A', 'destination':'B',
                    'time':0, 'mode':'stand'}])
    return sim


class GammaWalkingTests(unittest.TestCase):
    def test_gamma_sampling_and_same_draw_across_congestion_scenarios(self):
        on, off = make_sim(), make_sim(congestion=False)
        on.run(0); off.run(0)
        expected = 6 * random.Random(42 + 100003).gammavariate(16, 1/16)
        self.assertAlmostEqual(on.queue.peek().time, expected)
        self.assertAlmostEqual(off.queue.peek().time, expected)

    def test_deterministic_walking_equals_mean(self):
        sim = make_sim(stochastic=False)
        sim.run(0)
        self.assertAlmostEqual(sim.queue.peek().time, 6.0)

    def test_shape_validation(self):
        for shape in (0, -2, float('inf'), float('nan')):
            with self.assertRaises(ValueError):
                make_sim(shape=shape)

    def test_no_walk_when_origin_at_stand(self):
        graph = CityGraph()
        graph.add_node('A', 0, 0)
        sim = TaxiSimulator(graph, [('S', 'A', 1)], fleet_size=1,
                            enable_rebalance=False, distance_choice_enabled=False)
        sim.add_demand([{'id':'P1', 'origin':'A', 'destination':'A',
                         'time':0, 'mode':'stand'}])
        sim.run(0)
        self.assertEqual(sim.passengers['P1'].walked_km, 0)

if __name__ == '__main__':
    unittest.main()
