"""Analyse spatial and behavioural passenger mobility over 24 hours.

Outputs: mobility_by_run.csv, mobility_by_period.csv,
         mobility_passengers.csv and mobility_stationarity.png. are used
         to track each step of simultion
"""
import argparse
import csv
import math
import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, stdev

from generators.demand_generator import generate_demand, period_at, area_rates, CITY_CENTRE_COORDS
from generators.network_generator import generate_network

PERIODS = ('morning', 'daytime', 'evening', 'night')
MEASURES = (
    ('centre_origin_share_pct', 'City-centre origins (%)'),
    ('mean_trip_distance_km', 'Mean passenger ride distance (km)'),
    ('stand_choice_pct', 'Passengers choosing stands (%)'),
    ('mean_walking_minutes', 'Mean duration among walkers (min)'),
)


def origin_area(node):
    x, y = map(int, node.removeprefix('n').split('_'))
    return 'centre' if (x, y) in CITY_CENTRE_COORDS else 'residential'


def mean_or_none(values):
    return mean(values) if values else None


def write_csv(path, rows, columns):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def prep_distances(graph, stand_specs):
    nodes = tuple(graph.nodes)
    distances = {}
    for source in nodes:
        for target in nodes:
            d, _path = graph.shortest_path(source, target)
            distances[source, target] = d
    stand_locations = [(sid, node) for sid, node, capacity in stand_specs]
    nearest = {}
    for node in nodes:
        candidates = [(distances[node, stand_node], sid, stand_node)
                      for sid, stand_node in stand_locations
                      if math.isfinite(distances[node, stand_node])]
        if not candidates:
            nearest[node] = (math.inf, None)
        else:
            dist, _sid, stand_node = min(candidates)
            nearest[node] = (dist, stand_node)
    return distances, nearest


def replay_requests(requests, seed, start, distances, nearest, shape=16.0,
                    decay_km=0.5, walking_speed=5.0):
    
    choose_rng = random.Random(seed + 200003)
    walk_rng = random.Random(seed + 100003)
    for request in requests:  # sorted by generated request time
        origin, destination = request['origin'], request['destination']
        when = start + timedelta(minutes=float(request['time']))
        period = period_at(when)
        area = origin_area(origin)
        initial_preference = request['mode']
        chosen_stand = False
        walking_distance = None
        walking_minutes = None
        pickup = origin
        if initial_preference == 'stand':
            distance, stand_node = nearest[origin]
            if stand_node is not None and math.isfinite(distance):
                
                if choose_rng.random() < math.exp(-distance / decay_km):
                    chosen_stand = True
                    pickup = stand_node
                    walking_distance = distance
                    expected_walk = 60.0 * distance / walking_speed
                    walking_minutes = expected_walk
                    if expected_walk > 0:
                        walking_minutes *= walk_rng.gammavariate(shape, 1.0 / shape)
        trip_distance = distances[pickup, destination]
        yield {
            'seed': seed,
            'arrival_minute': request['time'],
            'period': period,
            'origin_area': area,
            'origin': origin,
            'destination': destination,
            'initial_mode': initial_preference,
            'final_mode': 'stand' if chosen_stand else 'app',
            'pickup_node': pickup,
            'trip_distance_km': round(trip_distance, 5) if math.isfinite(trip_distance) else '',
            'walk_distance_km': round(walking_distance, 5) if walking_distance is not None else '',
            'walk_minutes': round(walking_minutes, 5) if walking_minutes is not None else '',
        }


def summarize_period(rows, seed, period):
    count = len(rows)
    walkers = [r for r in rows if r['final_mode'] == 'stand']
    lengths = [float(r['trip_distance_km']) for r in rows if r['trip_distance_km'] != '']
    walks = [float(r['walk_minutes']) for r in walkers]
    return {
        'seed': seed, 'period': period, 'request_count': count,
        'centre_origins': sum(r['origin_area'] == 'centre' for r in rows),
        'stand_requests': len(walkers),
        'centre_origin_share_pct': 100 * sum(r['origin_area'] == 'centre' for r in rows) / count if count else None,
        'mean_trip_distance_km': mean_or_none(lengths),
        'stand_choice_pct': 100 * len(walkers) / count if count else None,
        'mean_walking_minutes': mean_or_none(walks),
        'walking_count': len(walks),
    }


def average_with_ci(values):
    values = [x for x in values if x is not None]
    if not values:
        return None, None, None, 0
    m = mean(values)
    if len(values) == 1:
        return m, None, None, 1
    sem = stdev(values) / math.sqrt(len(values))
    return m, m - 1.96 * sem, m + 1.96 * sem, len(values)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=int, default=30)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--network-seed', type=int, default=7)
    parser.add_argument('--start-datetime', default='2026-10-30T08:00:00')
    parser.add_argument('--output', default='results/mobility_stationarity')
    parser.add_argument('--walking-shape', type=float, default=16.0)
    parser.add_argument('--walking-speed', type=float, default=5.0)
    parser.add_argument('--decay-km', type=float, default=0.5)
    args = parser.parse_args()
    if args.runs < 2:
        parser.error('--runs must be >= 2 to form across-run confidence intervals')
    if args.walking_shape <= 0 or args.walking_speed <= 0 or args.decay_km <= 0:
        parser.error('walking shape, speed and decay must be positive')

    start = datetime.fromisoformat(args.start_datetime)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    graph, stands = generate_network(seed=args.network_seed)
    distances, nearest = prep_distances(graph, stands)
    all_runs, all_passengers = [], []
    for index in range(args.runs):
        seed = args.seed + index
        requests = generate_demand(graph=graph, horizon=1440, seed=seed,
                                   start_datetime=start)
        rows = list(replay_requests(requests, seed, start, distances, nearest,
                                    args.walking_shape, args.decay_km, args.walking_speed))
        all_passengers.extend(rows)
        by_period = defaultdict(list)
        for row in rows:
            by_period[row['period']].append(row)
        for period in PERIODS:
            all_runs.append(summarize_period(by_period[period], seed, period))
        print(f'Run {index + 1}/{args.runs}: seed={seed}, requests={len(rows)}, '
              f'stand choices={sum(r["final_mode"] == "stand" for r in rows)}', flush=True)

    summary = []
    for period in PERIODS:
        matching = [r for r in all_runs if r['period'] == period]
        rates = area_rates(next(start + timedelta(minutes=j) for j in range(1440)
                                if period_at(start + timedelta(minutes=j)) == period))
        theoretical_share = 100.0 * rates['centre'] / (rates['centre'] + rates['residential'])
        for key, display in MEASURES:
            avg, low, high, n = average_with_ci([r[key] for r in matching])
            summary.append({
                'period': period, 'measure': key, 'replications_with_data': n,
                'replication_mean': round(avg, 5) if avg is not None else '',
                'ci95_low': round(low, 5) if low is not None else '',
                'ci95_high': round(high, 5) if high is not None else '',
                'theoretical_centre_share_pct': round(theoretical_share, 5) if key == 'centre_origin_share_pct' else '',
            })

    write_csv(output / 'mobility_by_run.csv', all_runs,
              ['seed', 'period', 'request_count', 'centre_origins', 'stand_requests',
               'walking_count'] + [key for key, label in MEASURES])
    write_csv(output / 'mobility_by_period.csv', summary,
              ['period', 'measure', 'replications_with_data', 'replication_mean',
               'ci95_low', 'ci95_high', 'theoretical_centre_share_pct'])
    write_csv(output / 'mobility_passengers.csv', all_passengers,
              ['seed', 'arrival_minute', 'period', 'origin_area', 'origin', 'destination',
               'initial_mode', 'final_mode', 'pickup_node', 'trip_distance_km',
               'walk_distance_km', 'walk_minutes'])

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(13, 9), constrained_layout=True)
    x = list(range(4))
    for axis, (key, title) in zip(axes.flat, MEASURES):
        rows = [next(row for row in summary if row['period'] == p and row['measure'] == key)
                for p in PERIODS]
        values = [float(r['replication_mean']) if r['replication_mean'] != '' else math.nan
                  for r in rows]
        for i, r in enumerate(rows):
            samples = [run[key] for run in all_runs if run['period'] == PERIODS[i]
                       and run[key] is not None]
            axis.scatter([i + (j % 7 - 3) * 0.027 for j in range(len(samples))],
                         samples, s=12, alpha=0.15, color='gray', zorder=1)
        axis.plot(x, values, 'o-', lw=1.8, label='Mean across replications', zorder=3)
        for i, row in enumerate(rows):
            if row['ci95_low'] != '':
                axis.plot([i, i], [float(row['ci95_low']), float(row['ci95_high'])],
                          linewidth=4, alpha=0.6, zorder=2)
        if key == 'centre_origin_share_pct':
            expected = [float(row['theoretical_centre_share_pct']) for row in rows]
            axis.plot(x, expected, 's--', label='Theoretical origin share')
            axis.set_ylim(0, 100)
        if key == 'stand_choice_pct':
            axis.set_ylim(bottom=0)
        if key == 'mean_walking_minutes':
            axis.text(0.01, 0.02, 'Conditional on choosing a stand',
                      transform=axis.transAxes, fontsize=8, alpha=0.7)
        axis.set_title(title)
        axis.set_xticks(x, [p.capitalize() for p in PERIODS])
        axis.grid(alpha=0.2)
        axis.legend(fontsize=8)
    fig.suptitle(f'Spatial and behavioural mobility by time of day ({args.runs} seeds, 24 h)', fontsize=14)
    fig.savefig(output / 'mobility_stationarity.png', dpi=165)
    plt.close(fig)

    print('\nSummary (replication averages, 95% normal-approximation intervals):')
    for row in summary:
        print(f'  {row["period"]:8} {row["measure"]:27}: '
              f'{row["replication_mean"]} [{row["ci95_low"]}, {row["ci95_high"]}]'
              f' (n={row["replications_with_data"]})')
    print('\nInterpretation: origin mix is explicitly time-dependent. Other measures')
    print('can vary because the mixture of origin locations changes, even though')
    print('destination choice, distance-based stand acceptance and Gamma rules')
    print('remain constant conditional on location/distance. Confidence intervals')
    print('measure Monte Carlo uncertainty, not calibration to real city data.')
    print('Files saved in:', output.resolve())


if __name__ == '__main__':
    main()
