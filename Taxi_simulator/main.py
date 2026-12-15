import argparse
import json
import subprocess
import sys
from pathlib import Path
from datetime import datetime
from generators.network_generator import generate_network
from generators.demand_generator import generate_demand
from simulation import TaxiSimulator


def run(taxis=20, horizon=480, speed=30, seed=42, rebalance=True,
        output='results', congestion=True, stochastic_walking=True,
        walking_shape=16.0, plot_walking=False, max_walk_minutes=None,
        start_datetime='2026-10-30T08:00:00', plot_arrivals=False,
        plot_stand_choice=False, plot_trip_distances=False,
        network_seed=7, stand_capacity=12, parking=None, plot_network=False):
    """Build graph and requests in memory; run simulation; optionally save plots."""
    graph, stands = generate_network(seed=network_seed, stand_capacity=stand_capacity,
                                     parking=parking)
    graph.traffic_start = datetime.fromisoformat(start_datetime)
    demand_rows = generate_demand(graph=graph, horizon=horizon, seed=seed,
                                  start_datetime=start_datetime)
    sim = TaxiSimulator(graph, stands, fleet_size=taxis, speed_kmh=speed,
                        horizon=horizon, seed=seed, enable_rebalance=rebalance,
                        enable_congestion=congestion, stochastic_walking=stochastic_walking,
                        walking_shape=walking_shape, max_walk_minutes=max_walk_minutes,
                        distance_choice_enabled=True)
    sim.add_demand(demand_rows)
    summary = sim.run()
    sim.metrics.save(output, summary)
    if plot_arrivals:
        from simulation.arrival_plots import save_arrival_plots
        saved = save_arrival_plots(demand_rows, output, start_datetime, horizon)
        print('Arrival plot/data:', ', '.join(map(str, saved)))
    if plot_walking:
        from simulation.walking_plots import save_walking_plots
        saved = save_walking_plots(sim, output)
        print('Walking plot/data:', ', '.join(map(str, saved)))
    if plot_stand_choice:
        from simulation.stand_choice_plots import save_stand_choice_plot
        print('Stand choice plot:', save_stand_choice_plot(sim, output))
    if plot_trip_distances:
        from simulation.trip_distance_plots import save_trip_distance_plots
        saved = save_trip_distance_plots(sim, output)
        print('Ride distances:', ', '.join(map(str, saved)))
    if plot_network:
        from generators.plot_network import plot_network as save_city_plot
        print('Road network:', save_city_plot(output=f'{output}/city_network.png',
                                              graph=graph, stands=stands))
    return sim, summary



EXPERIMENT_SCRIPTS = {
    'kpis': 'evaluate_taxi_kpis.py',
    'poisson': 'validate_poisson_stationarity.py',
    'mobility': 'analyze_mobility_stationarity.py',
    'congestion': 'compare_congestion.py',
    'queue': 'plot_poisson_queue.py',
    'queue-no-congestion': 'plot_queue_no_congestion.py',
    'transient': 'evaluate_taxi_transient.py',
    'sensitivity': 'evaluate_taxi_transient_sensitivity.py',
}


PLOT_COMMANDS = {
    'arrival-plot': '--plot-arrivals',
    'stand-choice-plot': '--plot-stand-choice',
    'trip-distance-plot': '--plot-trip-distances',
    'walking-plot': '--plot-walking',
    'network-plot': '--plot-network',
}


TEST_COMMANDS = {
    'test-exponential-arrivals': 'test_exponential_arrivals.py',
    'test-gamma-walking': 'test_gamma_walking.py',
    'test-interruptible-returns': 'test_interruptible_returns.py',
}

ALL_PLOT_FLAGS = (
    '--plot-network', '--plot-arrivals', '--plot-walking',
    '--plot-stand-choice', '--plot-trip-distances',
)


def dispatch_command(argv):
    if not argv:
        return False

    command = argv[0]
    folder = Path(__file__).resolve().parent

    if command == 'list':
        print('Commands: simulation, plots, metrics, ' + ', '.join(EXPERIMENT_SCRIPTS))
        print('Plot commands: ' + ', '.join(PLOT_COMMANDS))
        print('Test commands: ' + ', '.join(TEST_COMMANDS) + ', tests')
        print('Use: python main.py COMMAND [arguments]')
        print('For experiment options: python main.py COMMAND --help')
        print('Original: python main.py --horizon 1440 --seed 42')
        return True

    if (command not in ('simulation', 'plots', 'metrics', 'tests')
            and command not in EXPERIMENT_SCRIPTS
            and command not in PLOT_COMMANDS
            and command not in TEST_COMMANDS):
        return False

    (folder / 'results').mkdir(parents=True, exist_ok=True)

    if command == 'tests' or command in TEST_COMMANDS:
        if command == 'tests':
            pattern = 'test_*.py'
        else:
            pattern = TEST_COMMANDS[command]
            if not (folder / 'tests' / pattern).is_file():
                raise SystemExit('Missing test: ' + str(folder / 'tests' / pattern))
        
        cmd = [sys.executable, '-m', 'unittest', 'discover',
               '-s', 'tests', '-p', pattern, '-v', *argv[1:]]
    elif command in ('simulation', 'plots', 'metrics') or command in PLOT_COMMANDS:
        forwarded = list(argv[1:])
        if command == 'plots':
            forwarded.extend(flag for flag in ALL_PLOT_FLAGS if flag not in forwarded)
        elif command in PLOT_COMMANDS:
            flag = PLOT_COMMANDS[command]
            if flag not in forwarded:
                forwarded.append(flag)
        
        cmd = [sys.executable, str(folder / 'main.py'), *forwarded]
    else:
        target = folder / EXPERIMENT_SCRIPTS[command]
        if not target.is_file():
            raise SystemExit('Missing script: ' + str(target))
        cmd = [sys.executable, str(target), *argv[1:]]

    result = subprocess.run(cmd, cwd=folder)
    raise SystemExit(result.returncode)


if __name__ == '__main__':
    if dispatch_command(sys.argv[1:]):
        raise SystemExit(0)
    Path("results").mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(description='Python-only discrete-event taxi simulator')
    parser.add_argument('--taxis', type=int, default=20)
    parser.add_argument('--horizon', type=float, default=480)
    parser.add_argument('--speed', type=float, default=30)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--network-seed', type=int, default=7)
    parser.add_argument('--stand-capacity', type=int, default=12)
    parser.add_argument('--no-rebalance', action='store_true')
    parser.add_argument('--no-congestion', action='store_true')
    parser.add_argument('--deterministic-walking', action='store_true')
    parser.add_argument('--walking-shape', type=float, default=16.0)
    parser.add_argument('--max-walk-minutes', type=float, default=None)
    parser.add_argument('--start-datetime', default='2026-10-30T08:00:00')
    parser.add_argument('--output', default='results')
    parser.add_argument('--plot-walking', action='store_true')
    parser.add_argument('--plot-arrivals', action='store_true')
    parser.add_argument('--plot-stand-choice', action='store_true')
    parser.add_argument('--plot-trip-distances', action='store_true')
    parser.add_argument('--plot-network', action='store_true')
    args = parser.parse_args()
    _, results = run(taxis=args.taxis, horizon=args.horizon, speed=args.speed,
                     seed=args.seed, network_seed=args.network_seed,
                     stand_capacity=args.stand_capacity,
                     rebalance=not args.no_rebalance, congestion=not args.no_congestion,
                     stochastic_walking=not args.deterministic_walking,
                     walking_shape=args.walking_shape, max_walk_minutes=args.max_walk_minutes,
                     start_datetime=args.start_datetime, output=args.output,
                     plot_walking=args.plot_walking, plot_arrivals=args.plot_arrivals,
                     plot_stand_choice=args.plot_stand_choice,
                     plot_trip_distances=args.plot_trip_distances,
                     plot_network=args.plot_network)
    print(json.dumps(results, indent=2))
