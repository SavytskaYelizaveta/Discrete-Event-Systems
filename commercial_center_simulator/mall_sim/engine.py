# Discrete-event simulation engine: future event list, resources with FIFO queues
# and time-weighted statistics.

import heapq
from collections import deque

import numpy as np


class Simulator:
    def __init__(self):
        self.now = 0.0
        self._events = []           # heap of (time, sequence number, action, args)
        self._sequence = 0
        self.events_processed = 0

    def schedule(self, delay, action, *args):
        self.schedule_at(self.now + delay, action, *args)

    def schedule_at(self, time, action, *args):
        heapq.heappush(self._events, (time, self._sequence, action, args))
        self._sequence += 1

    def run(self, until=None):
        while self._events:
            time, _, action, args = heapq.heappop(self._events)
            if until is not None and time > until:
                self.now = until
                return
            self.now = time
            self.events_processed += 1
            action(*args)


class TimeSeries:
    # Piecewise-constant quantity (number busy, queue length, ...) recorded at its change points.

    def __init__(self, value=0):
        self.times = [0.0]
        self.values = [value]

    def update(self, time, value):
        if time == self.times[-1]:
            self.values[-1] = value
        else:
            self.times.append(time)
            self.values.append(value)

    def _durations(self, t_start, t_end):
        t = np.array(self.times + [max(t_end, self.times[-1])])
        left = np.clip(t[:-1], t_start, t_end)
        right = np.clip(t[1:], t_start, t_end)
        return np.array(self.values, dtype=float), right - left

    def time_average(self, t_start, t_end):
        values, durations = self._durations(t_start, t_end)
        return float(np.sum(values * durations) / (t_end - t_start))

    def fraction_at_least(self, level, t_start, t_end):
        values, durations = self._durations(t_start, t_end)
        return float(np.sum(durations[values >= level]) / (t_end - t_start))

    def sample(self, grid):
        index = np.searchsorted(self.times, grid, side="right") - 1
        return np.array(self.values)[index]


class Resource:
    # `capacity` identical units (stalls, servers, tables, ...) with one FIFO queue.
    # Units are seized with request() and freed with release().

    def __init__(self, sim, name, capacity):
        self.sim = sim
        self.name = name
        self.capacity = capacity
        self.busy = 0
        self.blocked = 0            # units held by entities that finished but cannot move on
        self.queue = deque()        # (entity, time of request, callback)
        self.busy_ts = TimeSeries()
        self.queue_ts = TimeSeries()
        self.blocked_ts = TimeSeries()
        self.waits = []             # waiting time of every granted request

    def is_full(self):
        return self.busy >= self.capacity

    def request(self, entity, on_granted):
        if self.busy < self.capacity:
            self.busy += 1
            self.busy_ts.update(self.sim.now, self.busy)
            self.waits.append(0.0)
            self.sim.schedule(0, on_granted)
        else:
            self.queue.append((entity, self.sim.now, on_granted))
            self.queue_ts.update(self.sim.now, len(self.queue))

    def release(self):
        if self.queue:
            # The freed unit goes directly to the first in line
            _, requested_at, on_granted = self.queue.popleft()
            self.queue_ts.update(self.sim.now, len(self.queue))
            self.waits.append(self.sim.now - requested_at)
            self.sim.schedule(0, on_granted)
        else:
            self.busy -= 1
            self.busy_ts.update(self.sim.now, self.busy)

    def cancel(self, entity):
        # Remove a waiting entity (reneging)
        for item in self.queue:
            if item[0] is entity:
                self.queue.remove(item)
                self.queue_ts.update(self.sim.now, len(self.queue))
                return True
        return False

    def change_blocked(self, delta):
        self.blocked += delta
        self.blocked_ts.update(self.sim.now, self.blocked)
