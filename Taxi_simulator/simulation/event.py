
from enum import Enum
from itertools import count
from queue import PriorityQueue
import math


class EventType(Enum):
    REQUEST = 1 #passenger requests taxi from their current location
    WALK_COMPLETE = 2  #client reaches taxi by walking to the nearest stand
    PICKUP = 3
    DROPOFF = 4
    TAXI_ARRIVE_STAND = 5
    REBALANCE_COMPLETE = 6
    REBALANCE = 7
    ABANDON = 8 # client gives up waiting because taxi didn't arrive within acceptable time


# Completion events are processed before arrivals, abandonment and rebalancing
# when they have the same timestamp.
EVENT_PRIORITY = {
    EventType.DROPOFF: 0,
    EventType.PICKUP: 1,
    EventType.TAXI_ARRIVE_STAND: 2,
    EventType.REBALANCE_COMPLETE: 2,
    EventType.WALK_COMPLETE: 3,
    EventType.REQUEST: 4,
    EventType.ABANDON: 5,
    EventType.REBALANCE: 6,
}


class Event:
    def __init__(self, time, event_type, entity_id=None, args=None):
        if not math.isfinite(time) or time < 0:
            raise ValueError('Event time must be finite and nonnegative')
        self.time = float(time)
        self.event_type = EventType(event_type)
        self.entity_id = entity_id
        self.args = args or {}
        self.sequence = -1  # assigned when the event enters the queue

    def __lt__(self, other):
        return (self.time, EVENT_PRIORITY[self.event_type], self.sequence) < (other.time, EVENT_PRIORITY[other.event_type], other.sequence)


    def __repr__(self):
        return f'Event({self.time}, {self.event_type}, {self.entity_id!r}, {self.args})'

# use Python's existing Priority Queue and add some specific functionality
# that we need for our simulation
# Unlike a standard FIFO queue, it retrieves the event considering smallest
# according to Event._lt_() comparison
class EventQueue:
    """PriorityQueue with a monotonically increasing tie-break counter."""
    def __init__(self):
        self._queue = PriorityQueue()
        self._counter = count()

    # insert Event object in the queue
    def put(self, event):
        if not isinstance(event, Event):
            raise TypeError('Expected Event object')
        event.sequence = next(self._counter)
        self._queue.put(event)
        return event
    
    # wrapper for "put" method, easier syntaxis
    def push(self, time, event_type, entity_id='', **args):
        return self.put(Event(time, event_type, entity_id, args))

    def pop(self):
        return self._queue.get_nowait()

    def peek(self):
        # see the next event in the queue without removing it
        # useful for checking stopping criteria
        with self._queue.mutex:
            return self._queue.queue[0] if self._queue.queue else None

    def empty(self):
        return self._queue.empty()

    def __len__(self):
        return self._queue.qsize()
