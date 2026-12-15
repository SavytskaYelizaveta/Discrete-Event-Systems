import argparse
import os

from mall_sim import experiments
from mall_sim.config import Config
from mall_sim.model import STREAM_NAMES
from mall_sim.rng import max_replications


def main():
    parser = argparse.ArgumentParser(
        description="Discrete-event simulation of a commercial and entertainment complex.")
    parser.add_argument("--experiment", default="base",
                        choices=["base", "scenarios", "tables", "parking", "demand", "validate", "all"],
                        help="base: KPIs and plots of the base scenario; scenarios: several named "
                             "scenarios compared; tables / parking / demand: influence of the number of "
                             "tables / parking stalls / demand level; validate: checks of the simulator "
                             "(conservation, Little's law, uncongested case, Erlang-B); all: everything")
    parser.add_argument("--replications", type=int, default=10,
                        help="number of independent replications (default: 10)")
    parser.add_argument("--seed", type=int, default=12345, help="LCG seed (default: 12345)")
    parser.add_argument("--stalls", type=int, help="number of parking stalls")
    parser.add_argument("--tables", type=int, help="number of food court tables")
    parser.add_argument("--demand", type=float, help="demand scale, multiplies all arrival rates")
    parser.add_argument("--output", default="results", help="folder for plots and tables (default: results)")
    parser.add_argument("--no-plots", action="store_true", help="do not create plots")
    args = parser.parse_args()

    limit = max_replications(len(STREAM_NAMES))
    if not 1 <= args.replications <= limit:
        parser.error(f"--replications must be between 1 and {limit}")
    if args.seed <= 0:
        parser.error("--seed must be positive")

    cfg = Config(seed=args.seed)
    if args.stalls is not None:
        cfg.parking_stalls = args.stalls
    if args.tables is not None:
        cfg.tables = args.tables
    if args.demand is not None:
        if args.demand <= 0:
            parser.error("--demand must be positive")
        cfg.demand_scale = args.demand
    os.makedirs(args.output, exist_ok=True)
    plots = not args.no_plots

    runs = {
        "validate": lambda: experiments.validation(cfg, args.replications),
        "base": lambda: experiments.base_scenario(cfg, args.replications, args.output, plots),
        "scenarios": lambda: experiments.scenarios_experiment(cfg, args.replications, args.output, plots),
        "tables": lambda: experiments.tables_experiment(cfg, args.replications, args.output, plots),
        "parking": lambda: experiments.parking_experiment(cfg, args.replications, args.output, plots),
        "demand": lambda: experiments.demand_experiment(cfg, args.replications, args.output, plots),
    }
    for name, run in runs.items():
        if args.experiment in (name, "all"):
            print("=" * 100)
            run()


if __name__ == "__main__":
    main()
