
import csv
import math
from pathlib import Path


def save_trip_distance_plots(simulator, output='results', bins=16):
    
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    if bins < 1:
        raise ValueError('bins must be at least 1')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)

    rows = []
    for p in sorted(simulator.passengers.values(), key=lambda p: (p.requested_at, p.id)):
        if p.requested_at > simulator.horizon:
            continue
        pickup = p.pickup_node or p.origin
        distance, path = simulator.graph.shortest_path(pickup, p.destination)
        if not math.isfinite(distance):
            raise ValueError(f'No directed road path for passenger {p.id}: {pickup} -> {p.destination}')
        rows.append((p.id, p.requested_at, p.origin, pickup, p.destination,
                     p.mode, round(distance, 6), str(p.state.value)))

    csv_path = output / 'passenger_trip_distances.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(['passenger_id', 'request_time_min', 'origin_node', 'pickup_node',
                         'destination_node', 'final_mode', 'ride_distance_km', 'state_at_horizon'])
        writer.writerows(rows)

    distances = [row[6] for row in rows]
    completed = [row[6] for row in rows if row[7] == 'completed']
    fig, ax = plt.subplots(figsize=(10, 5.5))
    if distances:
        right = max(distances)
        edges = [i * (right * 1.000001) / bins for i in range(bins + 1)] if right > 0 else [-0.5, 0.5]
        ax.hist(distances, bins=edges, color='tab:blue', alpha=0.65,
                label=f'All requests (n={len(distances)})', edgecolor='white')
        ax.hist(completed, bins=edges, histtype='step', color='tab:orange',
                linewidth=2, label=f'Completed rides (n={len(completed)})')
        mean = sum(distances) / len(distances)
        ax.axvline(mean, color='black', linestyle='--', linewidth=1.6,
                   label=f'Mean requested ride distance: {mean:.2f} km')
        ax.legend()
    else:
        ax.text(0.5, 0.5, 'No passenger requests in the simulation horizon',
                transform=ax.transAxes, ha='center', va='center')
    ax.set_title('Passenger trip-distance distribution (shortest directed-road paths)')
    ax.set_xlabel('Passenger ride distance (km)')
    ax.set_ylabel('Number of passenger requests')
    ax.grid(axis='y', alpha=0.25)
    fig.tight_layout()
    png_path = output / 'trip_distance_distribution.png'
    fig.savefig(png_path, dpi=170)
    plt.close(fig)
    return (png_path, csv_path)
