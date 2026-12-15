
import json
from main import run


def main():
    summaries = {}
    for label, enabled in (("with_congestion", True), ("without_congestion", False)):
        _, summaries[label] = run(
            taxis=20, horizon=480, speed=30, seed=42,
            rebalance=True, congestion=enabled, stochastic_walking=True,
            output=f'results/{label}',
        )
    print(f'{"Metric":<35} {"With congestion":>20} {"Without congestion":>20}')
    print('-' * 79)
    for key in ('requests', 'assigned', 'completed', 'unserved_at_end',
                'mean_wait_minutes', 'mean_ride_minutes',
                'total_distance_km', 'mean_taxi_occupied_utilization'):
        a, b = summaries['with_congestion'][key], summaries['without_congestion'][key]
        print(f'{key:<35} {a:>20} {b:>20}')
    with open('results/congestion_comparison.json', 'w', encoding='utf-8') as f:
        json.dump(summaries, f, indent=2)


if __name__ == '__main__':
    main()
