from collections import Counter
from math import isfinite, exp
import random

from .entities import Taxi, Passenger, TaxiStand, TaxiState, PassengerState
from .event import Event, EventQueue, EventType
from metrics.metrics import Metrics

class Network:

    def __init__(self, graph, stand_specs=None):
        from .utils import CityGraph
        if not isinstance(graph, CityGraph):
            raise TypeError('Network requires a CityGraph')
        self.graph = graph
        self.nodes = graph.nodes
        self.adj = graph.adj
        self.congestion = graph.congestion
        self.stand_specs = list(stand_specs or [])
        self.edge_lookup = {
            (source, target): distance
            for source, outgoing in graph.adj.items()
            for target, distance in outgoing
        }

    def get_node(self, node_id):
        return self.nodes.get(str(node_id))

    def get_edge(self, from_node_id, to_node_id):
        return self.edge_lookup.get((str(from_node_id), str(to_node_id)))

    def get_connected_nodes(self, node_id):
        return [target for target, _ in self.adj[str(node_id)]]

    def shortest_path(self, from_node_id, to_node_id, by_time=False):
        return self.graph.shortest_path(str(from_node_id), str(to_node_id), by_time=by_time)

    def route(self, source, target, speed_kmh, walking=False, use_congestion=True):
        return self.graph.route(source, target, speed_kmh, walking=walking,
                                use_congestion=use_congestion)

    def edge_minutes(self, u, v, speed_kmh, use_congestion=True):
        return self.graph.edge_minutes(u, v, speed_kmh, use_congestion)

    def edge_distance(self, u, v):
        return self.graph.edge_distance(u, v)

    def find_shortest_path(self, from_node_id, to_node_id):
        
        _, path = self.shortest_path(from_node_id, to_node_id)
        return path or None

    def build_networkx_graph(self, is_visualize=False):
       
        try:
            import networkx as nx
        except ImportError as exc:
            raise ImportError('Install networkx for graph visualization') from exc
        graph = nx.DiGraph()
        for node_id, xy in self.nodes.items():
            graph.add_node(node_id, pos=xy)
        for (u, v), distance in self.edge_lookup.items():
            graph.add_edge(u, v, weight=distance)
        self.G = graph
        if is_visualize:
            import matplotlib.pyplot as plt
            pos = {node: xy for node, xy in self.nodes.items()}
            nx.draw(graph, pos, with_labels=True, node_color='skyblue', arrows=True)
            plt.title('Taxi city road network')
            plt.show()
        return graph


class Demand:
    

    def __init__(self, demand):
        self.demand = list(demand)

    def __iter__(self):
        return iter(self.demand)

    def __len__(self):
        return len(self.demand)


class TaxiSimulator:
    def __init__(self, graph, stand_specs, fleet_size=15, speed_kmh=30,
                 walking_kmh=5, horizon=480, rebalance_interval=30,
                 abandon_after=60, seed=42, enable_rebalance=True,
                 enable_congestion=True, stochastic_walking=True, walking_shape=16.0,
                 max_walk_minutes=None, distance_choice_enabled=True,
                 stand_choice_decay_km=0.5):
        if fleet_size < 1 or horizon <= 0 or speed_kmh <= 0 or walking_kmh <= 0:
            raise ValueError('Invalid fleet size, speeds, or horizon')
        if not isfinite(walking_shape) or walking_shape <= 0:
            raise ValueError('walking_shape must be positive and finite')
        if max_walk_minutes is not None and (not isfinite(max_walk_minutes) or max_walk_minutes < 0):
            raise ValueError('max_walk_minutes must be finite and nonnegative')
        if not isfinite(stand_choice_decay_km) or stand_choice_decay_km <= 0:
            raise ValueError('stand_choice_decay_km must be positive and finite')
        self.distance_choice_enabled = bool(distance_choice_enabled)
        self.stand_choice_decay_km = float(stand_choice_decay_km)
        self.choice_rng = random.Random(seed + 200003)
        self.max_walk_minutes = float(max_walk_minutes) if max_walk_minutes is not None else float('inf')
        self.walking_shape = float(walking_shape)
        self.graph = graph
        self.clock = 0.0
        self.graph.traffic_minutes = 0.0
        self.horizon = float(horizon)
        self.speed = float(speed_kmh)
        self.walking_speed = float(walking_kmh)
        self.rebalance_interval = float(rebalance_interval)
        self.abandon_after = float(abandon_after)
        self.enable_rebalance = enable_rebalance
        self.enable_congestion = bool(enable_congestion)
        self.stochastic_walking = bool(stochastic_walking)
        self.rng = random.Random(seed)
        self.walk_rng = random.Random(seed + 100003)
        self.queue = EventQueue()
        self.metrics = Metrics()
        self.passengers = {}
        self.stands = {sid: TaxiStand(sid, node, cap) for sid, node, cap in stand_specs}
        self.taxis = {}
        self.demand_by_node = Counter()
        self.pending = []
        self.vehicle_motions = {}  # moving taxi -> timed route segments
        if len({sid for sid, _, _ in stand_specs}) != len(stand_specs):
            raise ValueError('Stand IDs must be unique')
        for stand in self.stands.values():
            if stand.node not in graph.nodes:
                raise ValueError(f'Stand {stand.id} has unknown graph node')
        if sum(s.capacity for s in self.stands.values()) < fleet_size:
            raise ValueError('Initial total stand capacity must fit the fleet')
        for i in range(fleet_size):
            stand = min((s for s in self.stands.values() if s.free_spaces > 0), key=lambda s: (len(s.taxi_ids), s.id))
            taxi = Taxi(f'T{i:03d}', stand.node, stand_id=stand.id, simulator=self)
            stand.taxi_ids.add(taxi.id)
            self.taxis[taxi.id] = taxi
        # Start availability tracking with the initial fleet state at t=0.
        self.metrics.update_availability(0.0, self.taxis)
        if self.enable_rebalance and rebalance_interval > 0 and rebalance_interval < horizon:
            self.queue.push(rebalance_interval, EventType.REBALANCE)

    def add_demand(self, rows):
        for row in rows:
            if row['id'] in self.passengers:
                raise ValueError('Duplicate passenger id: ' + row['id'])
            if row['origin'] not in self.graph.nodes or row['destination'] not in self.graph.nodes:
                raise ValueError('Demand references unknown node')
            if row['mode'] not in ('app', 'stand'):
                raise ValueError('Mode must be app or stand')
            if not isfinite(row['time']) or row['time'] < 0:
                raise ValueError('Invalid passenger arrival time')
            passenger = Passenger(row['id'], row['origin'], row['destination'], float(row['time']), row['mode'], simulator=self)
            self.passengers[passenger.id] = passenger
            passenger.start()

    def _update_taxi_counts(self):
        """Estimate number of taxis currently traversing each directed road.
        """
        counts = Counter()
        for taxi in self.taxis.values():
            motion = taxi.return_motion or self.vehicle_motions.get(taxi.id)
            if not motion:
                continue
            elapsed = self.clock - motion['start_time']
            if elapsed < 0:
                continue
            elapsed -= motion.get('lead_minutes', 0.0)
            if elapsed < 0:
                continue
            for (u, v), minutes in zip(zip(motion['path'], motion['path'][1:]), motion['edge_minutes']):
                if elapsed < minutes - 1e-9:
                    counts[(u, v)] += 1
                    break
                elapsed -= minutes
        self.graph.taxi_counts = counts

    def _remember_movement(self, taxi, start, end, duration, lead_minutes=0.0):
        """Remember a scheduled movement to estimate road occupancy later."""
        _, path = self.graph.shortest_path(start, end)
        if len(path) < 2:
            self.vehicle_motions.pop(taxi.id, None)
            return
        segments = [self.graph.edge_minutes(u, v, self.speed, self.enable_congestion)
                    for u, v in zip(path, path[1:])]
        self.vehicle_motions[taxi.id] = dict(start_time=self.clock, path=path,
            lead_minutes=lead_minutes, edge_minutes=segments)

    def _route(self, start, end, speed=None):
        # Routes are shortest DISTANCE, regardless of traffic.
        # For walking, return the mean duration. Sample once when walking begins.
        self._update_taxi_counts()
        distance, duration, _ = self.graph.route(
            start, end, speed or self.speed, walking=speed is not None,
            use_congestion=self.enable_congestion)
        return distance, duration

    def _closest_stand(self, node, require_space=False):
        choices = []
        for s in self.stands.values():
            if require_space and s.free_spaces <= 0:
                continue
            distance, _ = self._route(node, s.node)
            if isfinite(distance):
                choices.append((distance, s.id, s))
        return min(choices)[2] if choices else None

    def _leave_stand(self, taxi):
        if taxi.stand_id:
            self.stands[taxi.stand_id].depart(taxi.id)
            taxi.stand_id = None

    def _return_position(self, taxi):
        motion = taxi.return_motion
        if motion is None:
            return taxi.node, 0.0, 0.0, 0.0
        elapsed = max(0.0, min(self.clock - motion['start_time'],
                               motion['duration_minutes']))
        driven = 0.0
        path = motion['path']
        if elapsed <= 1e-9:
            return path[0], 0.0, 0.0, 0.0
        for (u, v), edge_minutes in zip(zip(path, path[1:]), motion['edge_minutes']):
            edge_km = self.graph.edge_distance(u, v)
            if elapsed < edge_minutes - 1e-9:
                fraction = elapsed / edge_minutes
                driven += edge_km * fraction
                return v, edge_km * (1.0 - fraction), edge_minutes - elapsed, driven
            elapsed -= edge_minutes
            driven += edge_km
            if elapsed <= 1e-9:
                return v, 0.0, 0.0, driven
        return path[-1], 0.0, 0.0, motion['distance_km']

    def _dispatch(self):
        # FIFO among waiting passengers, nearest road-distance idle taxi for each.
        for pid in list(self.pending):
            passenger = self.passengers[pid]
            if passenger.state != PassengerState.WAITING:
                self.pending.remove(pid)
                continue
            options = []
            for taxi in self.taxis.values():
                if taxi.state == TaxiState.IDLE:
                    # A returning taxi is available, even mid-road. Determine
                    # its next reachable node and the remaining edge distance.
                    if taxi.return_motion is not None:
                        anchor, remaining, remaining_time, _ = self._return_position(taxi)
                    else:
                        anchor, remaining, remaining_time = taxi.node, 0.0, 0.0
                    road_dist, road_minutes = self._route(anchor, passenger.pickup_node)
                    dist = remaining + road_dist
                    pickup_minutes = remaining_time + road_minutes
                    if isfinite(pickup_minutes):
                        options.append((dist, taxi.id, pickup_minutes, taxi))
            if not options:
                continue
            dist, _, duration, taxi = min(options)
            if taxi.return_motion is not None:
                anchor, _ = taxi.interrupt_return()
                taxi.node = anchor  # route anchor reached during pickup travel
                self.metrics.record(self.clock, 'return_interrupted', taxi.id,
                                    passenger=pid)
            else:
                self._leave_stand(taxi)
            taxi.start_pickup(passenger, dist, duration)
            # For interrupted returns, the remaining edge is completed first.
            anchor = taxi.node
            self._remember_movement(taxi, anchor, passenger.pickup_node, duration)
            self.pending.remove(pid)
            self.metrics.counters['assigned'] += 1
            self.metrics.record(self.clock, 'assigned', pid, taxi=taxi.id, road_distance_km=round(dist, 3))

    def _send_to_stand(self, taxi):
        if taxi.state != TaxiState.IDLE or taxi.return_motion is not None:
            return
        stand = self._closest_stand(taxi.node, require_space=True)
        if stand is None:
            return  # remain idle in the street if every stand is full
        if stand.node == taxi.node:
            taxi.arrive_at_stand(stand)
            return
        dist, duration = self._route(taxi.node, stand.node)
        if taxi.return_to_stand(stand, dist, duration) is None:
            return
        self.vehicle_motions.pop(taxi.id, None)
        self.metrics.counters['return_trips'] += 1
        self.metrics.record(self.clock, 'return_to_stand', taxi.id, stand=stand.id)

    def stand_acceptance_probability(self, distance_km):
        """Conditional willingness given initial 30% stand preference.

       
        """
        if distance_km < 0:
            raise ValueError('Walking distance must be nonnegative')
        return exp(-distance_km / self.stand_choice_decay_km)

    def _request(self, pid):
        p = self.passengers[pid]
        self.metrics.counters['requests'] += 1
        self.demand_by_node[p.origin] += 1

        
        if p.mode == 'stand':
            stand = self._closest_stand(p.origin)
            if stand is not None:
                dist, expected_minutes = self._route(
                    p.origin, stand.node, self.walking_speed)
                # Independent Bernoulli trial for stand preference acceptance.
                # At zero distance, acceptance is 100% of the initial stand
                # candidates
                willing = (not self.distance_choice_enabled or
                           self.choice_rng.random() < self.stand_acceptance_probability(dist))
                if willing and isfinite(expected_minutes) and expected_minutes <= self.max_walk_minutes:
                    walk_minutes = expected_minutes
                    if self.stochastic_walking and expected_minutes > 0:
                        walk_minutes *= self.walk_rng.gammavariate(
                            self.walking_shape, 1.0 / self.walking_shape)
                    if walk_minutes <= self.max_walk_minutes:
                        p.walk_expected_minutes = expected_minutes
                        if expected_minutes > 0:
                            p.walk_gamma_rate = self.walking_shape / expected_minutes
                            p.walk_reciprocal_mean_rate = 1.0 / expected_minutes
                        p.start_walking(stand.id, stand.node, dist, walk_minutes)
                        self.metrics.counters['stand_requests'] += 1
                        self.metrics.record(self.clock, 'request', pid, mode='stand')
                        return

            
            p.mode = 'app'
            self.metrics.record(self.clock, 'stand_walk_declined', pid,
                                max_walk_minutes=self.max_walk_minutes)

        self.metrics.counters['app_requests'] += 1
        p.pickup_node = p.origin
        self._start_waiting(p)
        self.metrics.record(self.clock, 'request', pid, mode='app')

    def _start_waiting(self, p):
        p.start_waiting()
        self.pending.append(p.id)
        self._dispatch()

    def _pickup(self, pid, taxi_id):
        p, taxi = self.passengers[pid], self.taxis[taxi_id]
        if p.state != PassengerState.ASSIGNED or taxi.state != TaxiState.TO_PICKUP:
            return
        self.metrics.counters['picked_up'] += 1
        dist, duration = self._route(p.pickup_node, p.destination)
        if not isfinite(dist):
            raise RuntimeError('Unreachable passenger destination')
        taxi.start_ride(p, dist, duration)
        self._remember_movement(taxi, p.pickup_node, p.destination, duration)
        self.metrics.record(self.clock, 'pickup', pid, taxi=taxi_id)

    def _dropoff(self, pid, taxi_id):
        p, taxi = self.passengers[pid], self.taxis[taxi_id]
        taxi.finish_ride(p)
        self.vehicle_motions.pop(taxi.id, None)
        self.metrics.counters['completed'] += 1
        self.metrics.record(self.clock, 'dropoff', pid, taxi=taxi_id)
        self._dispatch()  
        if taxi.state == TaxiState.IDLE:
            self._send_to_stand(taxi)

    def _arrive_stand(self, taxi_id, stand_id, generation=None):
        taxi, stand = self.taxis[taxi_id], self.stands[stand_id]
        if generation is not None:
            
            if (taxi.return_motion is None or
                taxi.return_generation != generation or
                taxi.return_motion['stand_id'] != stand_id):
                return
            taxi.finish_return(stand)
        else:
            
            if taxi.state != TaxiState.REBALANCING:
                return
            taxi.arrive_at_stand(stand)
        self.vehicle_motions.pop(taxi_id, None)
        self.metrics.record(self.clock, 'arrive_stand', taxi_id, stand=stand_id)
        self._dispatch()

    def _rebalance(self):
        
        destinations = []
        for stand in self.stands.values():
            if stand.free_spaces <= 0:
                continue
            demand = sum(count for node, count in self.demand_by_node.items()
                         if self._closest_stand(node) and self._closest_stand(node).id == stand.id)
            destinations.append((-demand, stand.id, stand))
        if destinations:
            negative_demand, _, target = min(destinations)
            if negative_demand < 0:
                sources = []
                for taxi in self.taxis.values():
                    if taxi.state == TaxiState.IDLE and taxi.return_motion is None and taxi.stand_id != target.id:
                        source_demand = sum(count for node, count in self.demand_by_node.items()
                                            if self._closest_stand(node) and self._closest_stand(node).id == taxi.stand_id)
                        if source_demand < -negative_demand:
                            dist, duration = self._route(taxi.node, target.node)
                            if isfinite(dist):
                                sources.append((source_demand, dist, taxi.id, duration, taxi))
                if sources:
                    _, dist, _, duration, taxi = min(sources)
                    self._leave_stand(taxi)
                    taxi.rebalance_to(target, dist, duration)
                    self._remember_movement(taxi, taxi.node, target.node, duration)
                    self.metrics.counters['rebalances'] += 1
                    self.metrics.record(self.clock, 'rebalance', taxi.id, destination=target.id)
        next_time = self.clock + self.rebalance_interval
        if self.rebalance_interval > 0 and next_time < self.horizon:
            self.queue.push(next_time, EventType.REBALANCE)

    def schedule_event(self, event: Event):
        """Schedule an Event returned by an entity"""
        if event.time + 1e-9 < self.clock:
            raise ValueError('Cannot schedule an event in the past')
        return self.queue.put(event)

    def setup(self, demand_rows):
        """Register demand and schedule all initial passenger request events."""
        self.add_demand(demand_rows)

    def handle_event(self, event: Event):
        """Dispatch a single event to the corresponding taxi-system action."""
        kind, entity_id = event.event_type, event.entity_id
        if kind == EventType.REQUEST:
            self._request(entity_id)
        elif kind == EventType.WALK_COMPLETE:
            self._start_waiting(self.passengers[entity_id])
        elif kind == EventType.PICKUP:
            self._pickup(entity_id, event.args['taxi_id'])
        elif kind == EventType.DROPOFF:
            self._dropoff(entity_id, event.args['taxi_id'])
        elif kind in (EventType.TAXI_ARRIVE_STAND, EventType.REBALANCE_COMPLETE):
            self._arrive_stand(entity_id, event.args['stand_id'], event.args.get('generation'))
        elif kind == EventType.REBALANCE:
            self._rebalance()
        elif kind == EventType.ABANDON:
            passenger = self.passengers[entity_id]
            if passenger.state == PassengerState.WAITING:
                passenger.state = PassengerState.ABANDONED
                self.metrics.counters['abandoned'] += 1
                if entity_id in self.pending:
                    self.pending.remove(entity_id)
                self.metrics.record(self.clock, 'abandoned', entity_id)
        else:
            raise ValueError(f'Unsupported event type: {kind}')

    def run(self, until=None):
        """Execute events at or before the horizon, leaving future events queued.

       
        """
        cutoff = self.horizon if until is None else min(float(until), self.horizon)
        if cutoff < self.clock:
            raise ValueError('Cannot run backwards in time')
        while self.queue and self.queue.peek().time <= cutoff:
            event = self.queue.pop()
            if event.time + 1e-9 < self.clock:
                raise RuntimeError('Simulation time went backwards')
            self.clock = event.time
            self.graph.traffic_minutes = self.clock
            self.handle_event(event)
            self.metrics.update_availability(self.clock, self.taxis)
        self.clock = cutoff
        self.metrics.update_availability(cutoff, self.taxis)
        self.metrics.counters['unserved_at_end'] = sum(
            p.state not in (PassengerState.COMPLETED, PassengerState.ABANDONED)
            and p.requested_at <= cutoff for p in self.passengers.values())
        summary = self.metrics.summary(self.passengers, self.taxis, cutoff)
        
        partial_return_km = sum(
            self._return_position(taxi)[3]
            for taxi in self.taxis.values() if taxi.return_motion is not None
        )
        summary['total_distance_km'] = round(summary['total_distance_km'] + partial_return_km, 3)
        return summary
