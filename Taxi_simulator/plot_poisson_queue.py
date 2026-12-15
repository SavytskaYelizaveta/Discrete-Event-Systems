"""Poisson-to-Normal demonstration and taxi demand/availability/queue analysis.


"""
import argparse
import csv
import math
from pathlib import Path
from datetime import datetime, timedelta


def poisson_pmf(k, mu):
    if k < 0:
        return 0.0
    if mu == 0:
        return float(k == 0)
    return math.exp(-mu + k * math.log(mu) - math.lgamma(k + 1))


def normal_bin_probability(k, mu):
    sigma = math.sqrt(mu)
    z0 = (k - 0.5 - mu) / (sigma * math.sqrt(2))
    z1 = (k + 0.5 - mu) / (sigma * math.sqrt(2))
    return (math.erf(z1) - math.erf(z0)) / 2


def plot_poisson_normal(output, means=(4, 13, 52, 208)):
    import matplotlib.pyplot as plt
    columns = 2
    rows = math.ceil(len(means) / columns)
    fig, axs = plt.subplots(rows, columns, figsize=(12, 4.4 * rows), constrained_layout=True)
    axs = axs.flatten() if hasattr(axs, 'flatten') else [axs]
    for ax, mu in zip(axs, means):
        if mu <= 0:
            raise ValueError('Every Poisson mean must be positive')
        sd = math.sqrt(mu)
        lower = max(0, int(math.floor(mu - 4 * sd)))
        upper = int(math.ceil(mu + 4 * sd))
        ks = list(range(lower, upper + 1))
        exact = [poisson_pmf(k, mu) for k in ks]
        approx = [normal_bin_probability(k, mu) for k in ks]
        ax.bar(ks, exact, width=0.9, alpha=0.65, label='Poisson: exact probability')
        ax.plot(ks, approx, '-', linewidth=2, label='Normal: continuity-corrected')
        ax.set_title(f'Expected arrivals μ = {mu:g} (standard deviation = {sd:.2f})')
        ax.set_xlabel('Number of passenger arrivals in the interval')
        ax.set_ylabel('Probability')
        ax.grid(axis='y', alpha=0.2)
        ax.legend(fontsize=8)
    for ax in axs[len(means):]:
        ax.axis('off')
    fig.suptitle('Poisson counts approach the Normal approximation as μ increases', fontsize=14)
    path = output / 'poisson_vs_normal.png'
    fig.savefig(path, dpi=170)
    plt.close(fig)
    return path


def _as_state(value):
    return value.value if hasattr(value, 'value') else str(value)


def reconstruct_system_trace(sim):
    passenger_states = {pid: 'new' for pid in sim.passengers}
    taxi_states = {tid: 'idle' for tid in sim.taxis}
    queue_count = 0
    idle_count = len(taxi_states)
    trace = [(0.0, queue_count, idle_count)]
    last_time = None
    for entry in sim.metrics.event_log:
        action = entry.get('action')
        if action not in ('passenger_state_change', 'taxi_state_change'):
            continue
        t = float(entry['time'])
        if last_time is not None and t > last_time + 1e-9:
            trace.append((last_time, queue_count, idle_count))
        entity = entry['entity']
        new = _as_state(entry['new_state'])
        if action == 'passenger_state_change':
            old = passenger_states[entity]
            if old == 'waiting':
                queue_count -= 1
            if new == 'waiting':
                queue_count += 1
            passenger_states[entity] = new
        else:
            old = taxi_states[entity]
            if old == 'idle':
                idle_count -= 1
            if new == 'idle':
                idle_count += 1
            taxi_states[entity] = new
        last_time = t
        if queue_count < 0 or not 0 <= idle_count <= len(taxi_states):
            raise AssertionError('Invalid queue/taxi count from recorded state transitions')
    if last_time is not None:
        trace.append((last_time, queue_count, idle_count))
    trace.append((float(sim.horizon), queue_count, idle_count))
    
    cleaned = []
    for record in trace:
        if cleaned and abs(cleaned[-1][0] - record[0]) < 1e-9:
            cleaned[-1] = record
        else:
            cleaned.append(record)
    return cleaned


def plot_arrivals_queue(sim, output, start_datetime, bin_minutes=60):
    
    import matplotlib.pyplot as plt
    horizon = float(sim.horizon)
    if bin_minutes <= 0:
        raise ValueError('bin_minutes must be positive')
    count = max(1, math.ceil(horizon / bin_minutes))
    bins = [0] * count
    
    for p in sim.passengers.values():
        t = float(p.requested_at)
        if 0 <= t < horizon:
            bins[min(int(t // bin_minutes), count - 1)] += 1
    bin_centres = [(i + 0.5) * bin_minutes for i in range(count)]
    trace = reconstruct_system_trace(sim)
    times = [a[0] for a in trace]
    queues = [a[1] for a in trace]
    idle = [a[2] for a in trace]

    fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True, constrained_layout=True)
    axes[0].bar(bin_centres, bins, width=0.88 * bin_minutes, color='tab:blue')
    axes[0].set_ylabel(f'Requests / {bin_minutes:g} min')
    axes[0].set_title('Actual arrivals (all passengers, including eventual stand walkers)')
    axes[1].step(times, idle, where='post', color='tab:green')
    axes[1].set_ylabel('Available taxis')
    axes[1].set_ylim(bottom=0, top=len(sim.taxis) + 1)
    axes[1].set_title('IDLE taxis available to dispatch (including return trips)')
    axes[2].step(times, queues, where='post', color='tab:red')
    axes[2].set_ylabel('Passengers queued')
    axes[2].set_xlabel('Simulation minutes since start')
    axes[2].set_ylim(bottom=0)
    axes[2].set_title('Passengers WAITING for taxi assignment (not walking or already assigned)')
    for ax in axes:
        ax.grid(alpha=0.22)
    start = datetime.fromisoformat(start_datetime)
    ticks = list(range(0, int(horizon) + 1, 120))
    if ticks[-1] != horizon:
        ticks.append(horizon)
    axes[-1].set_xticks(ticks)
    axes[-1].set_xticklabels([(start + timedelta(minutes=float(x))).strftime('%H:%M') for x in ticks])
    axes[-1].set_xlim(0, horizon)
    fig.suptitle('Passenger demand, taxi availability, and dispatch queue — one simulation', fontsize=15)
    path = output / 'arrivals_taxi_availability_queue.png'
    fig.savefig(path, dpi=170)
    plt.close(fig)

    csv_path = output / 'taxi_queue_trace.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['minute', 'waiting_for_assignment', 'available_idle_taxis'])
        writer.writerows(trace)
    counts_path = output / 'arrivals_by_interval.csv'
    with counts_path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['start_minute', 'end_minute', 'requests'])
        writer.writerows((i * bin_minutes, min((i + 1) * bin_minutes, horizon), bins[i]) for i in range(count))
    return path, csv_path, counts_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--horizon', type=float, default=180, help='Minutes; 180=3 h, 720=12 h')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--taxis', type=int, default=20)
    parser.add_argument('--bin-minutes', type=int, default=60)
    parser.add_argument('--start-datetime', default='2026-10-30T08:00:00')
    parser.add_argument('--output', default='results/poisson_queue_analysis')
    parser.add_argument('--no-congestion', action='store_true')
    parser.add_argument('--poisson-only', action='store_true', help='Only draw Poisson vs Normal; skip simulation')
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    print('Saved:', plot_poisson_normal(out))
    if args.poisson_only:
        return
    from main import run
    sim, summary = run(taxis=args.taxis, horizon=args.horizon, seed=args.seed,
                       start_datetime=args.start_datetime, output=str(out),
                       congestion=not args.no_congestion)
    outputs = plot_arrivals_queue(sim, out, args.start_datetime, args.bin_minutes)
    for path in outputs:
        print('Saved:', path)
    print('Requests:', summary['requests'], 'Completed:', summary['completed'])
    trace = reconstruct_system_trace(sim)
    print('Maximum observed assignment queue:', max(row[1] for row in trace))
    print('Minimum available taxi count:', min(row[2] for row in trace))


if __name__ == '__main__':
    main()
