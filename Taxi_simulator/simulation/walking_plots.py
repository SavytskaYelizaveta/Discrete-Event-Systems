import csv
from pathlib import Path


def save_walking_plots(simulator, output_dir):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    passengers = [p for p in simulator.passengers.values()
                  if p.mode == 'stand' and p.requested_at <= simulator.clock
                  and getattr(p, 'walk_duration_minutes', None) is not None]
    passengers.sort(key=lambda p: (p.requested_at, p.id))
    
    if not passengers:
        print('No recorded stand walks. Ensure simulation/entities.py is the updated version.')
    rows = []
    for p in passengers:
        end_time = p.walk_start_time + p.walk_duration_minutes
        completed_walk = end_time <= simulator.clock + 1e-9
        rows.append({
            'passenger_id': p.id,
            'request_time_min': p.requested_at,
            'distance_km': p.walked_km,
            'expected_walk_min': p.walk_expected_minutes,
            'sampled_walk_min': p.walk_duration_minutes,
            'gamma_rate_per_min': p.walk_gamma_rate,
            'reciprocal_mean_rate_per_min': p.walk_reciprocal_mean_rate,
            'walking_completed_by_cutoff': completed_walk,
        })
    csv_file = output / 'passenger_walking.csv'
    with csv_file.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            'passenger_id','request_time_min','distance_km','expected_walk_min',
            'sampled_walk_min','gamma_rate_per_min',
            'reciprocal_mean_rate_per_min','walking_completed_by_cutoff'])
        writer.writeheader()
        writer.writerows(rows)

    # For all stand passengers, display individual values in request-time order.
    fig, ax = plt.subplots(figsize=(11, 5))
    x = list(range(1, len(rows) + 1))
    actual = [r['sampled_walk_min'] for r in rows]
    expected = [r['expected_walk_min'] for r in rows]
    ax.plot(x, actual, marker='o', markersize=3, linewidth=1, label='Sampled walking duration')
    ax.plot(x, expected, linestyle='--', linewidth=1, label='Expected walking duration')
    incomplete = [(i, v) for i, (r, v) in enumerate(zip(rows, actual), start=1)
                  if not r['walking_completed_by_cutoff']]
    if incomplete:
        ax.scatter([i for i, _ in incomplete], [v for _, v in incomplete],
                   marker='x', s=45, label='Walk ends after simulation cutoff')
    ax.set(title='Passenger walking times to taxi stands',
           xlabel='Stand passenger (ordered by request time)', ylabel='Walking duration (minutes)')
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    time_file = output / 'walking_times.png'
    fig.savefig(time_file, dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 5))
    gamma = [(i,r['gamma_rate_per_min']) for i,r in enumerate(rows, start=1)
             if r['gamma_rate_per_min'] is not None]
    ax.scatter([i for i,_ in gamma], [v for _,v in gamma], s=20,
               label='Gamma rate β = k / expected walking time')
    ax.set(title='Gamma walking-time rate parameters by passenger',
           xlabel='Stand passenger (ordered by request time)',
           ylabel='Gamma rate parameter β (1/min)')
    ax.grid(alpha=0.25)
    ax.legend()
    fig.tight_layout()
    rate_file = output / 'walking_rates.png'
    fig.savefig(rate_file, dpi=160)
    plt.close(fig)
    return csv_file, time_file, rate_file
