"""Replicated full-simulator KPI evaluation 
"""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean, stdev


KPI_FIELDS = (
    ('mean_wait_minutes', 'Passenger wait', 'minutes'),
    ('mean_walking_minutes', 'Walking time', 'minutes'),
    ('mean_taxi_availability_rate', 'Taxi availability', '%'),
    ('mean_taxi_occupied_utilization', 'Occupied utilization', '%'),
    ('completion_rate', 'Completed requests', '%'),
)

# Student's t
T_95 = [None, 12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365,
        2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131,
        2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069,
        2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042]


def t95(df):
    if df <= 30:
        return T_95[df]
    z = 1.959963984540054
    return z + (z**3 + z) / (4*df) + (5*z**5 + 16*z**3 + 3*z) / (96*df**2)


def describe(values):
    
    values = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    n = len(values)
    if n == 0:
        return {'n': 0, 'mean': None, 'std_dev': None,
                'ci95_lower': None, 'ci95_upper': None}
    avg = mean(values)
    if n == 1:
        return {'n': 1, 'mean': avg, 'std_dev': None,
                'ci95_lower': None, 'ci95_upper': None}
    sd = stdev(values)
    halfwidth = t95(n - 1) * sd / math.sqrt(n)
    return {'n': n, 'mean': avg, 'std_dev': sd,
            'ci95_lower': avg - halfwidth, 'ci95_upper': avg + halfwidth}


def save_csv(path, rows, fieldnames):
    with path.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def save_plot(rows, stats, output):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('Matplotlib is missing; CSV and JSON summaries were saved. '
              'Install it with: pip install matplotlib')
        return None

    fig, axs = plt.subplots(3, 2, figsize=(12, 11))
    axs = axs.flat
    for i, (key, label, unit) in enumerate(KPI_FIELDS):
        ax = axs[i]
        vals = [(row['replication'], row[key]) for row in rows if row[key] is not None]
        if not vals:
            ax.text(.5, .5, 'No observations', transform=ax.transAxes,
                    ha='center', va='center')
        else:
            x = [v[0] for v in vals]
            y = [100 * v[1] if unit == '%' else v[1] for v in vals]
            ax.scatter(x, y, s=20, alpha=.7, label='Individual run')
            avg = stats[key]['mean']
            lo = stats[key]['ci95_lower']
            hi = stats[key]['ci95_upper']
            factor = 100 if unit == '%' else 1
            ax.axhline(avg * factor, linewidth=2, label='Mean')
            if lo is not None:
                ax.axhspan(lo * factor, hi * factor, alpha=.14,
                           label='95% CI of mean')
        ax.set_title(label)
        ax.set_xlabel('Replication')
        ax.set_ylabel(unit)
        ax.grid(alpha=.2)
        if i == 0:
            ax.legend(loc='best', fontsize=8)
    axs[5].axis('off')
    fig.suptitle('Taxi-system KPIs across independent stochastic replications',
                 fontsize=14)
    fig.tight_layout()
    path = output / 'kpi_replications.png'
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


def evaluate(args):
    if args.runs <= 0 or args.horizon <= 0 or args.taxis <= 0:
        raise ValueError('runs, horizon, and taxis must be positive')
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for index in range(args.runs):
        seed = args.seed + index
        
        from datetime import datetime
        from generators.network_generator import generate_network
        from generators.demand_generator import generate_demand
        from simulation import TaxiSimulator

        graph, stands = generate_network(seed=args.network_seed,
                                          stand_capacity=args.stand_capacity)
        graph.traffic_start = datetime.fromisoformat(args.start_datetime)
        demand = generate_demand(graph=graph, horizon=args.horizon, seed=seed,
                                 start_datetime=args.start_datetime)
        simulator = TaxiSimulator(
            graph, stands, fleet_size=args.taxis, speed_kmh=args.speed,
            horizon=args.horizon, seed=seed,
            enable_rebalance=not args.no_rebalance,
            enable_congestion=not args.no_congestion,
            stochastic_walking=True, walking_shape=args.walking_shape,
            distance_choice_enabled=True)
        simulator.add_demand(demand)
        summary = simulator.run()
        n_requests = summary['requests']
        row = {'replication': index + 1, 'seed': seed,
               'requests': n_requests, 'completed': summary['completed'],
               'stand_requests': summary['stand_requests'],
               'completion_rate': (summary['completed'] / n_requests
                                   if n_requests else None)}
        for key, _, _ in KPI_FIELDS:
            if key != 'completion_rate':
                row[key] = summary.get(key)
        rows.append(row)
        print(f"Run {index+1}/{args.runs}: seed={seed}, "
              f"requests={n_requests}, completed={summary['completed']}, "
              f"wait={summary.get('mean_wait_minutes')}, "
              f"walking={summary.get('mean_walking_minutes')}", flush=True)

    metrics = [key for key, _, _ in KPI_FIELDS]
    stats = {key: describe([row.get(key) for row in rows]) for key in metrics}
    
    for bounded_key in ('mean_taxi_availability_rate',
                        'mean_taxi_occupied_utilization', 'completion_rate'):
        entry = stats[bounded_key]
        if entry['ci95_lower'] is not None:
            entry['ci95_lower'] = max(0.0, entry['ci95_lower'])
            entry['ci95_upper'] = min(1.0, entry['ci95_upper'])
    stats['requests'] = describe([r['requests'] for r in rows])
    stats['completed'] = describe([r['completed'] for r in rows])
    save_csv(output / 'kpi_by_run.csv', rows,
             ['replication', 'seed', 'requests', 'completed', 'stand_requests'] + metrics)
    summary_rows = [
        {'metric': key, **data} for key, data in stats.items()
    ]
    save_csv(output / 'kpi_summary.csv', summary_rows,
             ['metric', 'n', 'mean', 'std_dev', 'ci95_lower', 'ci95_upper'])
    config = vars(args).copy()
    with (output / 'kpi_summary.json').open('w', encoding='utf-8') as file:
        json.dump({'configuration': config, 'statistics': stats}, file, indent=2)
    plot = save_plot(rows, stats, output)

    print('\nAcross-replication estimates (95% confidence intervals):')
    for key, label, unit in KPI_FIELDS:
        s = stats[key]
        factor = 100 if unit == '%' else 1
        if s['n'] == 0:
            print(f'  {label}: not observed')
        elif s['ci95_lower'] is None:
            print(f"  {label}: {s['mean'] * factor:.3f} {unit} (1 usable run)")
        else:
            print(f"  {label}: {s['mean'] * factor:.3f} {unit} "
                  f"(95% CI {s['ci95_lower'] * factor:.3f}"
                  f"–{s['ci95_upper'] * factor:.3f}; n={s['n']})")
    print(f'\nSaved to {output.resolve()}')
    if plot:
        print(f'Figure: {plot}')
    return rows, stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=int, default=30)
    parser.add_argument('--seed', type=int, default=42,
                        help='Replications use seed, seed+1, ..., seed+runs-1')
    parser.add_argument('--horizon', type=float, default=1440,
                        help='Simulated minutes; 1440 = 24 hours')
    parser.add_argument('--taxis', type=int, default=20)
    parser.add_argument('--speed', type=float, default=30)
    parser.add_argument('--network-seed', type=int, default=7)
    parser.add_argument('--stand-capacity', type=int, default=12)
    parser.add_argument('--walking-shape', type=float, default=16.0)
    parser.add_argument('--start-datetime', default='2026-10-30T08:00:00')
    parser.add_argument('--no-congestion', action='store_true')
    parser.add_argument('--no-rebalance', action='store_true')
    parser.add_argument('--output', default='results/kpi_evaluation')
    evaluate(parser.parse_args())


if __name__ == '__main__':
    main()
