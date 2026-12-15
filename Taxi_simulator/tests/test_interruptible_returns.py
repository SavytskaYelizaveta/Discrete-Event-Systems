import unittest
from simulation.utils import CityGraph
from simulation.simulator import TaxiSimulator
from simulation.entities import TaxiState
from simulation.event import EventType


class ReturnDispatchTests(unittest.TestCase):
    def test_idle_return_accepts_request_and_stale_arrival_is_ignored(self):
        graph = CityGraph()
        for name, x in [('A', 0), ('B', 1), ('C', 2), ('D', 3)]:
            graph.add_node(name, x, 0)
        for u, v in [('A', 'B'), ('B', 'C'), ('C', 'D')]:
            graph.add_edge(u, v, 1)
        sim = TaxiSimulator(graph, [('S1','A',1), ('S2','D',1)], fleet_size=1,
                            speed_kmh=60, horizon=30, enable_rebalance=False)
        taxi = next(iter(sim.taxis.values()))
        sim._leave_stand(taxi)
        taxi.node = 'B'
        sim._send_to_stand(taxi)  # returns from B to A
        self.assertEqual(taxi.state, TaxiState.IDLE)
        self.assertIsNotNone(taxi.return_motion)
        self.assertIn(taxi.id, sim.stands['S1'].incoming)
        sim.add_demand([{'id': 'P1', 'time': 0.5, 'origin': 'D',
                         'destination': 'C', 'mode': 'app'}])
        sim.run(1.1)  
        self.assertIsNone(taxi.return_motion)
        self.assertNotIn(taxi.id, sim.stands['S1'].incoming)
        self.assertEqual(taxi.state, TaxiState.TO_PICKUP)
        self.assertIsNone(taxi.stand_id)
        self.assertEqual(sim.metrics.counters['assigned'], 1)
        self.assertTrue(any(x['action']=='return_interrupted' for x in sim.metrics.event_log))
        self.assertAlmostEqual(taxi.distance_km, 0.5 + 3.5, places=6)
        sim.run(30)
        self.assertEqual(sim.metrics.counters['completed'], 1)

    def test_idle_taxi_can_finish_return_without_passenger(self):
        graph=CityGraph()
        graph.add_node('A',0,0);graph.add_node('B',1,0)
        graph.add_edge('A','B',1)
        sim=TaxiSimulator(graph,[('S1','A',1),('S2','B',1)],fleet_size=1,
                          speed_kmh=60,enable_rebalance=False,horizon=10)
        taxi=next(iter(sim.taxis.values()))
        sim._leave_stand(taxi)
        taxi.node='B'
        taxi.return_to_stand(sim.stands['S1'], 1, 1)
        sim.run(2)
        self.assertEqual(taxi.state,TaxiState.IDLE)
        self.assertIsNone(taxi.return_motion)
        self.assertEqual(taxi.stand_id,'S1')
        self.assertAlmostEqual(taxi.distance_km,1)

if __name__=='__main__':
    unittest.main()
