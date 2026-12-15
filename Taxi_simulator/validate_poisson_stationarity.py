
import argparse
import csv
import math
from pathlib import Path
from datetime import datetime, timedelta
from statistics import mean, stdev

from generators.network_generator import generate_network
from generators.demand_generator import (
    generate_demand, area_rates, CITY_CENTRE_COORDS,
)


def classify_origin(origin):
    
    x, y = (int(x) for x in origin[1:].split('_'))
    return 'centre' if (x, y) in CITY_CENTRE_COORDS else 'residential'


def expected_hourly_count(start, hour_index):
   
    start_hour = start + timedelta(hours=hour_index)
    expected = {'residential': 0.0, 'centre': 0.0}
    for minute in range(60):
        instant = start_hour + timedelta(minutes=minute, seconds=30)
        rates = area_rates(instant)
        for area in expected:
            expected[area] += rates[area] / 60.0
    return expected


def hourly_counts(requests, hours=24):
    counts = [{'residential': 0, 'centre': 0} for _ in range(hours)]
    for request in requests:
        index = int(float(request['time']) // 60)
        if 0 <= index < hours:
            counts[index][classify_origin(request['origin'])] += 1
    return counts


def save_csv(path, rows, columns):
    with open(path, 'w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=int, default=30,
                        help='Independent random-seed replications (default: 30)')
    parser.add_argument('--seed', type=int, default=42,
                        help='First seed; runs use consecutive seeds')
    parser.add_argument('--start-datetime', default='2026-10-30T08:00:00')
    parser.add_argument('--output', default='results/stationarity_analysis')
    parser.add_argument('--network-seed', type=int, default=7)
    parser.add_argument('--full-simulation', action='store_true',
                        help='Also run full 24-hour taxi simulation for each seed (slow)')
    parser.add_argument('--taxis', type=int, default=20)
    parser.add_argument('--no-congestion', action='store_true')
    args = parser.parse_args()
    if args.runs < 2:
        parser.error('--runs must be at least 2 for confidence intervals')

    start = datetime.fromisoformat(args.start_datetime)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    graph, stands = generate_network(seed=args.network_seed)
    graph.traffic_start = start
    raw_rows, taxi_rows = [], []
    observations = {a: [[] for _ in range(24)] for a in ('residential', 'centre')}

    for replication in range(args.runs):
        seed = args.seed + replication
        requests = generate_demand(graph=graph, horizon=1440, seed=seed,
                                   start_datetime=start)
        counts = hourly_counts(requests)
        for h, values in enumerate(counts):
            label = (start + timedelta(hours=h)).strftime('%H:%M')
            for area in observations:
                count = values[area]
                observations[area][h].append(count)
                raw_rows.append({'seed': seed, 'hour_index': h,
                                 'hour_start': label, 'area': area,
                                 'observed_requests': count})
        if args.full_simulation:
            from simulation import TaxiSimulator
            run_graph, run_stands = generate_network(seed=args.network_seed)
            run_graph.traffic_start = start
            simulator = TaxiSimulator(
                run_graph, run_stands, fleet_size=args.taxis, horizon=1440,
                seed=seed, enable_congestion=not args.no_congestion,
            )
            simulator.add_demand(requests)
            summary = simulator.run()
            taxi_rows.append({'seed': seed,
                              'requests': summary.get('requests'),
                              'completed': summary.get('completed'),
                              'mean_wait_minutes': summary.get('mean_wait_minutes'),
                              'unserved_at_end': summary.get('unserved_at_end')})
        print(f'Run {replication + 1}/{args.runs}: seed={seed}, '
              f'generated requests={len(requests)}', flush=True)

    summary_rows = []
    for h in range(24):
        expected = expected_hourly_count(start, h)
        for area in observations:
            samples = observations[area][h]
            avg, std = mean(samples), stdev(samples)
            se = std / math.sqrt(args.runs)
            summary_rows.append({
                'hour_index': h,
                'hour_start': (start + timedelta(hours=h)).strftime('%H:%M'),
                'area': area,
                'expected_requests': round(expected[area], 4),
                'mean_observed_requests': round(avg, 4),
                'sample_sd_across_runs': round(std, 4),
                'ci95_low': round(avg - 1.96 * se, 4),
                'ci95_high': round(avg + 1.96 * se, 4),
            })
    save_csv(output / 'arrivals_hourly_by_run.csv', raw_rows,
             ['seed', 'hour_index', 'hour_start', 'area', 'observed_requests'])
    save_csv(output / 'arrivals_hourly_summary.csv', summary_rows,
             ['hour_index', 'hour_start', 'area', 'expected_requests',
              'mean_observed_requests', 'sample_sd_across_runs',
              'ci95_low', 'ci95_high'])
    if taxi_rows:
        save_csv(output / 'taxi_run_metrics.csv', taxi_rows,
                 ['seed', 'requests', 'completed', 'mean_wait_minutes', 'unserved_at_end'])

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 1, figsize=(13, 9), sharex=True, constrained_layout=True)
    for axis, area, label in zip(axes, ('residential', 'centre'),
                                 ('Residential area', 'City centre')):
        rows = [r for r in summary_rows if r['area'] == area]
        x = list(range(24))
        theoretical = [r['expected_requests'] for r in rows]
        measured = [r['mean_observed_requests'] for r in rows]
        lower = [r['ci95_low'] for r in rows]
        upper = [r['ci95_high'] for r in rows]
        axis.step(x, theoretical, where='mid', lw=2.5, label='Theoretical mean (NHPP rate)')
        axis.plot(x, measured, 'o-', lw=1.6, ms=4,
                  label=f'Observed mean ({args.runs} independent seeds)')
        axis.fill_between(x, lower, upper, alpha=0.17, label='Approx. 95% CI for mean')
        axis.set_ylabel('Passenger arrivals per hour')
        axis.set_title(label)
        axis.set_ylim(bottom=0)
        axis.grid(alpha=0.22)
        axis.legend(loc='upper right')
    axes[-1].set_xticks(range(24))
    axes[-1].set_xticklabels([(start + timedelta(hours=h)).strftime('%H:%M')
                              for h in range(24)], rotation=55)
    axes[-1].set_xlabel('Beginning of one-hour interval (simulated local time)')
    fig.suptitle('Stationarity experiment: theoretical vs. observed Poisson arrivals', fontsize=14)
    fig.savefig(output / 'poisson_arrival_validation.png', dpi=170)
    plt.close(fig)

    totals = {area: sum(expected_hourly_count(start, h)[area] for h in range(24))
              for area in observations}
    print('\n24-hour theoretical expected requests:', totals,
          'total=', round(sum(totals.values()), 1))
    print('Interpretation: the expected rates change between periods, hence arrivals')
    print('have non-stationary increments across the day. A single noisy run is')
    print('not evidence of non-stationarity; the configured intensity is.')
    print('Saved results to:', output.resolve())


if __name__ == '__main__':
    main()
