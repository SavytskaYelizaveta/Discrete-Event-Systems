
import csv
from datetime import datetime, timedelta
from pathlib import Path

from generators.demand_generator import CITY_CENTRE_COORDS, area_rates


def save_arrival_plots(demand_rows, output='results', start_datetime='2026-10-30T08:00:00', horizon=480):
    
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    start = datetime.fromisoformat(start_datetime) if isinstance(start_datetime, str) else start_datetime
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if horizon <= 0:
        raise ValueError('horizon must be positive')

    # Quarter-hour samples visualize the piecewise-constant model rates.
    minute_marks = sorted(set([min(i * 15., float(horizon))
                               for i in range(int(horizon // 15) + 2)] + [float(horizon)]))
    rate_rows = []
    for minute in minute_marks:
        moment = start + timedelta(minutes=minute)
        rates = area_rates(moment)
        rate_rows.append((minute, moment.isoformat(timespec='minutes'), rates['residential'], rates['centre']))

    rate_csv = output / 'arrival_rate_profile.csv'
    with rate_csv.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(['minute_since_start', 'local_time', 'residential_rate_per_hour', 'centre_rate_per_hour'])
        writer.writerows(rate_rows)

    # Count realized arrivals from the actual demand used in the simulation.
    n_bins = int((horizon + 59.999999) // 60)
    counts = [{'residential': 0, 'centre': 0} for _ in range(n_bins)]
    for passenger in demand_rows:
        minute = float(passenger['time'])
        if minute < 0 or minute > horizon or not counts:
            continue
        node = passenger['origin']
        try:
            coord = tuple(map(int, node[1:].split('_')))
        except (ValueError, IndexError):
            coord = None
        area = 'centre' if coord in CITY_CENTRE_COORDS else 'residential'
        counts[min(int(minute // 60), n_bins - 1)][area] += 1

    observed_rows = []
    for i, count in enumerate(counts):
        begin = i * 60
        end = min((i + 1) * 60, float(horizon))
        hours = (end - begin) / 60
        observed_rows.append((begin, end, count['residential'], count['centre'],
                              count['residential'] / hours, count['centre'] / hours))

    counts_csv = output / 'arrival_counts_hourly.csv'
    with counts_csv.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(['start_minute', 'end_minute', 'residential_arrivals', 'centre_arrivals',
                         'residential_observed_per_hour', 'centre_observed_per_hour'])
        writer.writerows(observed_rows)

    fig, ax_observed = plt.subplots(figsize=(11, 5.5))
    midpoints = [(r[0] + r[1]) / 2 for r in observed_rows]
    ax_observed.plot(midpoints, [r[4] for r in observed_rows], 'o-', color='tab:blue', label='Residential')
    ax_observed.plot(midpoints, [r[5] for r in observed_rows], 'o-', color='tab:orange', label='City centre')
    ax_observed.set_ylabel('Observed requests / hour')
    ax_observed.set_xlabel('Simulated clock time')
    ax_observed.set_title('Actual passenger arrivals by area (hourly bins)')
    ax_observed.grid(alpha=.25)
    ax_observed.legend()
    ticks = list(range(0, int(horizon) + 1, 120))
    if not ticks or ticks[-1] != horizon:
        ticks.append(float(horizon))
    ax_observed.set_xticks(ticks)
    ax_observed.set_xticklabels([(start + timedelta(minutes=t)).strftime('%H:%M') for t in ticks])
    ax_observed.set_xlim(0, horizon)
    fig.tight_layout()
    png_path = output / 'arrival_rates.png'
    fig.savefig(png_path, dpi=170)
    plt.close(fig)
    return (png_path, rate_csv, counts_csv)
