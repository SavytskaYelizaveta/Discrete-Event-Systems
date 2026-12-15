
import argparse
from datetime import datetime, timedelta, time
import random

# Coordinates of centre nodes.
CITY_CENTRE_COORDS = {
    (2, 2), (3, 2), (4, 2), (5, 2),
    (2, 3), (3, 3), (4, 3), (5, 3),
    (2, 4), (3, 4), (4, 4),
}

# rates per hour across each area.
# residential, city centre
HOURLY_RATES = {
    'morning': (28.0, 12.0),  # 07:00–10:00: departures from homes
    'daytime': (12.0, 24.0),  # 10:00–16:00: activity in centre
    'evening': (20.0, 32.0),  # 16:00–20:00: evening travel
    'night':   (7.0, 10.0),  # remaining hours
}

# determine the period of day for a given datetime period
def period_at(moment):
    hour = moment.hour + moment.minute / 60 + moment.second / 3600
    if 7 <= hour < 10:
        return 'morning'
    if 10 <= hour < 16:
        return 'daytime'
    if 16 <= hour < 20:
        return 'evening'
    return 'night'

#retrive the arrival rates for each area at a given moment
def area_rates(moment):
    residential, centre = HOURLY_RATES[period_at(moment)]
    return {'residential': residential, 'centre': centre}

#determine the moment of the next rate change after a given moment
def next_rate_change(moment):
    today = moment.date()
    for hour in (7, 10, 16, 20):
        boundary = datetime.combine(today, time(hour=hour), tzinfo=moment.tzinfo)
        if boundary > moment:
            return boundary
    return datetime.combine(today + timedelta(days=1), time(hour=7),
                            tzinfo=moment.tzinfo)

#generate clients arrival times
def generate_area_arrivals(rng, area, start, horizon):
    arrivals = []
    period_start = 0.0
    while period_start < horizon:
        moment = start + timedelta(minutes=period_start)
        rate_per_hour = area_rates(moment)[area]
        next_boundary = next_rate_change(moment)
        boundary_minutes = (next_boundary - start).total_seconds() / 60.0
        period_end = min(float(horizon), boundary_minutes)
        if period_end <= period_start:
            raise RuntimeError('Non-increasing arrival-rate boundaries')

        if rate_per_hour > 0:
            t = period_start
            while True:
                t += rng.expovariate(rate_per_hour / 60.0)
                if t >= period_end:
                    break
                arrivals.append(t)
        period_start = period_end
    return arrivals

#complete passenger requests
def generate_demand(graph=None, horizon=480, stand_probability=0.3, seed=42,
                    start_datetime='2026-10-30T08:00:00'):
    if horizon <= 0 or not 0 <= stand_probability <= 1:
        raise ValueError('Invalid horizon or stand probability')
    if graph is None:
        from generators.network_generator import generate_network
        graph, _ = generate_network()
    nodes = list(graph.nodes)
    if len(nodes) < 2:
        raise ValueError('Demand requires at least two nodes')
    centre = [n for n in nodes if n.startswith('n') and
              tuple(map(int, n[1:].split('_'))) in CITY_CENTRE_COORDS]
    residential = [n for n in nodes if n not in centre]
    areas = {'centre': centre, 'residential': residential}
    start = (datetime.fromisoformat(start_datetime)
             if isinstance(start_datetime, str) else start_datetime)
    rng = random.Random(seed)
    events = []
    for area, area_nodes in areas.items():
        if not area_nodes:
            continue
        for t in generate_area_arrivals(rng, area, start, horizon):
            origin = rng.choice(area_nodes)
            destination = rng.choice([node for node in nodes if node != origin])
            mode = 'stand' if rng.random() < stand_probability else 'app'
            events.append((t, origin, destination, mode))
    events.sort(key=lambda entry: entry[0])
    return [{'id': f'P{i:05d}', 'time': round(t, 5),
             'origin': origin, 'destination': destination, 'mode': mode}
            for i, (t, origin, destination, mode) in enumerate(events)]

#execute file directly to generate demand
if __name__ == '__main__':
    rows = generate_demand()
    print('Generated requests:', len(rows))
