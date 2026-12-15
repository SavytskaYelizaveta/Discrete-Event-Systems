from enum import Enum
from typing import Optional

from .event import Event, EventType


class Node:

    def __init__(self, node_id, node_type='normal', x=0.0, y=0.0, capacity=0):
        self.id = str(node_id)
        self.type = node_type
        self.x = float(x)
        self.y = float(y)
        self.capacity = int(capacity)
        self.connected_nodes = []

    def add_connection(self, node):
        if node not in self.connected_nodes:
            self.connected_nodes.append(node)

    def __str__(self):
        return f'Node {self.id} ({self.type})'


class Edge:

    def __init__(self, from_node, to_node, distance, congestion=1.0):
        if distance <= 0:
            raise ValueError('Road distance must be positive')
        self.from_node = from_node
        self.to_node = to_node
        self.distance = float(distance)
        self.congestion = float(congestion)
        if self.congestion < 1.0:
            raise ValueError("Congestion must be at least 1.0")

    def get_travel_time(self, speed_kmh, use_congestion=True):
        if speed_kmh <= 0:
            raise ValueError('Speed must be positive')
        return 60.0 * self.distance * (self.congestion if use_congestion else 1.0) / speed_kmh


class TaxiState(str, Enum):
    IDLE = 'idle'
    TO_PICKUP = 'to_pickup'
    OCCUPIED = 'occupied'
    TO_STAND = 'to_stand'
    REBALANCING = 'rebalancing'


class PassengerState(str, Enum):
    NEW = 'new'
    WALKING = 'walking'
    WAITING = 'waiting'
    ASSIGNED = 'assigned'
    ONBOARD = 'onboard'
    COMPLETED = 'completed'
    ABANDONED = 'abandoned'


class TaxiStand:

    def __init__(self, stand_id, node, capacity):
        if capacity < 1:
            raise ValueError('Taxi stand capacity must be positive')
        self.id = str(stand_id)
        self.node = str(node)
        self.capacity = int(capacity)
        self.taxi_ids = set()
        self.incoming = set()

    @property
    def current_occupancy(self):
        return len(self.taxi_ids)

    @property
    def free_spaces(self):
        return self.capacity - len(self.taxi_ids) - len(self.incoming)

    def reserve_space(self, taxi_id):
        if taxi_id not in self.incoming and taxi_id not in self.taxi_ids:
            if self.free_spaces <= 0:
                return False
            self.incoming.add(taxi_id)
        return True

    def arrive(self, taxi_id):
        if taxi_id not in self.incoming and taxi_id not in self.taxi_ids and self.free_spaces <= 0:
            return False
        self.incoming.discard(taxi_id)
        self.taxi_ids.add(taxi_id)
        return True

    def depart(self, taxi_id):
        self.taxi_ids.discard(taxi_id)
        self.incoming.discard(taxi_id)

    def __str__(self):
        return f'TaxiStand {self.id} at {self.node} ({self.current_occupancy}/{self.capacity})'


class Passenger:

    def __init__(self, passenger_id, origin, destination, requested_at, mode='app', simulator=None):
        if mode not in ('app', 'stand'):
            raise ValueError('Passenger mode must be app or stand')
        self.id = str(passenger_id)
        self.origin = str(origin)
        self.destination = str(destination)
        self.requested_at = float(requested_at)
        self.mode = mode
        self.simulator = simulator
        self._state = PassengerState.NEW
        self.pickup_node: Optional[str] = None
        self.stand_id: Optional[str] = None
        self.taxi_id: Optional[str] = None
        self.waiting_since: Optional[float] = None
        self.assigned_at: Optional[float] = None
        self.picked_up_at: Optional[float] = None
        self.dropped_off_at: Optional[float] = None
        self.walked_km = 0.0
        self.walk_start_time = None
        self.walk_expected_minutes = None
        self.walk_duration_minutes = None
        self.walk_gamma_rate = None  # shape / expected duration
        self.walk_reciprocal_mean_rate = None  # 1 / expected duration
        self.current_path = []
        self.path_history = []

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, new_state):
        new_state = PassengerState(new_state)
        old_state = self._state
        if old_state != new_state and self.simulator is not None:
            self.simulator.metrics.record(
                self.simulator.clock, 'passenger_state_change', self.id,
                old_state=old_state.value, new_state=new_state.value)
        self._state = new_state

    def start(self):
        return self._schedule(self.requested_at, EventType.REQUEST)

    def _schedule(self, when, kind, **payload):
        if self.simulator is None:
            raise RuntimeError('Bind passenger to simulator before scheduling')
        return self.simulator.schedule_event(Event(when, kind, self.id, payload))

    def start_walking(self, stand_id, stand_node, distance_km, travel_minutes):
        self.stand_id = stand_id
        self.pickup_node = stand_node
        self.walked_km = distance_km
        self.walk_start_time = self.simulator.clock
        self.walk_duration_minutes = travel_minutes
        self.state = PassengerState.WALKING
        return self._schedule(self.simulator.clock + travel_minutes, EventType.WALK_COMPLETE)

    def start_waiting(self):
        self.state = PassengerState.WAITING
        self.waiting_since = self.simulator.clock
        if self.simulator.abandon_after > 0:
            return self._schedule(self.simulator.clock + self.simulator.abandon_after, EventType.ABANDON)
        return None

    def assign_taxi(self, taxi_id):
        self.taxi_id = taxi_id
        self.assigned_at = self.simulator.clock
        self.state = PassengerState.ASSIGNED

    def board(self):
        self.picked_up_at = self.simulator.clock
        self.state = PassengerState.ONBOARD

    def depart(self):
        self.dropped_off_at = self.simulator.clock
        self.state = PassengerState.COMPLETED

    def __str__(self):
        return f'Passenger {self.id} ({self.state.value}, {self.origin} -> {self.destination})'


class Taxi:

    def __init__(self, taxi_id, node, state=TaxiState.IDLE, stand_id=None,
                 passenger_id=None, distance_km=0.0, occupied_minutes=0.0,
                 busy_minutes=0.0, rides=0, simulator=None):
        self.id = str(taxi_id)
        self.node = str(node)
        self.simulator = simulator
        self._state = TaxiState(state)
        self.stand_id = stand_id
        self.passenger_id = passenger_id
        self.distance_km = float(distance_km)
        self.occupied_minutes = float(occupied_minutes)
        self.busy_minutes = float(busy_minutes)
        self.rides = int(rides)
        self.current_path = []
        self.path_history = []
        # An idle taxi can be driving back to a stand. Motion is tracked
        # separately from availability so it can accept requests.
        self.return_motion = None
        self.return_generation = 0

    @property
    def state(self):
        return self._state

    @state.setter
    def state(self, new_state):
        new_state = TaxiState(new_state)
        old_state = self._state
        if old_state != new_state and self.simulator is not None:
            self.simulator.metrics.record(
                self.simulator.clock, 'taxi_state_change', self.id,
                old_state=old_state.value, new_state=new_state.value)
        self._state = new_state

    def _schedule(self, duration_minutes, kind, entity_id=None, **payload):
        if self.simulator is None:
            raise RuntimeError('Bind taxi to simulator before scheduling')
        return self.simulator.schedule_event(Event(
            self.simulator.clock + duration_minutes, kind,
            self.id if entity_id is None else entity_id, payload))

    def start_pickup(self, passenger, distance_km, duration_minutes):
        self.state = TaxiState.TO_PICKUP
        self.passenger_id = passenger.id
        self.distance_km += distance_km
        self.busy_minutes += duration_minutes
        passenger.assign_taxi(self.id)
        return self._schedule(duration_minutes, EventType.PICKUP, passenger.id, taxi_id=self.id)

    def start_ride(self, passenger, distance_km, duration_minutes):
        self.node = passenger.pickup_node
        passenger.board()
        self.state = TaxiState.OCCUPIED
        self.distance_km += distance_km
        self.occupied_minutes += duration_minutes
        self.busy_minutes += duration_minutes
        return self._schedule(duration_minutes, EventType.DROPOFF, passenger.id, taxi_id=self.id)

    def finish_ride(self, passenger):
        passenger.depart()
        self.node = passenger.destination
        self.passenger_id = None
        self.rides += 1
        self.state = TaxiState.IDLE

    def return_to_stand(self, stand, distance_km, duration_minutes):
        if not stand.reserve_space(self.id):
            return None
        _, _, path = self.simulator.graph.route(self.node, stand.node, self.simulator.speed,
                                                   use_congestion=self.simulator.enable_congestion)
        if len(path) < 2:
            stand.depart(self.id)
            return None
        self.return_generation += 1
        self.return_motion = {
            'stand_id': stand.id, 'start_time': self.simulator.clock,
            'path': path, 'distance_km': distance_km,
            'duration_minutes': duration_minutes,
            'edge_minutes': [self.simulator.graph.edge_minutes(u, v, self.simulator.speed,
                                                                    self.simulator.enable_congestion)
                             for u, v in zip(path, path[1:])],
        }
        # The taxi remains available even while moving toward the stand.
        self.state = TaxiState.IDLE
        return self._schedule(duration_minutes, EventType.TAXI_ARRIVE_STAND,
                              stand_id=stand.id, generation=self.return_generation)

    def interrupt_return(self):
        motion = self.return_motion
        if motion is None:
            return self.node, 0.0
        anchor, remaining_km, remaining_minutes, driven = self.simulator._return_position(self)
        elapsed = max(0.0, min(self.simulator.clock - motion['start_time'],
                               motion['duration_minutes']))
        self.distance_km += driven
        self.busy_minutes += elapsed
        self.simulator.stands[motion['stand_id']].depart(self.id)
        self.return_motion = None
        self.return_generation += 1  # invalidates old stand-arrival event
        return anchor, remaining_km

    def finish_return(self, stand):
        motion = self.return_motion
        if motion is None:
            return False
        self.distance_km += motion['distance_km']
        self.busy_minutes += motion['duration_minutes']
        self.return_motion = None
        self.arrive_at_stand(stand)
        return True

    def rebalance_to(self, stand, distance_km, duration_minutes):
        if not stand.reserve_space(self.id):
            return None
        self.state = TaxiState.REBALANCING
        self.distance_km += distance_km
        self.busy_minutes += duration_minutes
        return self._schedule(duration_minutes, EventType.REBALANCE_COMPLETE, stand_id=stand.id)

    def arrive_at_stand(self, stand):
        if not stand.arrive(self.id):
            raise RuntimeError(f'Stand {stand.id} is full')
        self.node = stand.node
        self.stand_id = stand.id
        self.state = TaxiState.IDLE

    def __str__(self):
        return f'Taxi {self.id} ({self.state.value}, node={self.node})'
