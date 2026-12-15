# Experiments run from run_simulation.py:
#   base       KPIs and plots of the base scenario
#   scenarios  several named scenarios compared side by side
#   tables / parking / demand   influence of one input parameter (sweep)
#   validate   checks of the simulator against conservation laws, Little's law,
#              known input means, an uncongested case and the Erlang-B formula

import os
from dataclasses import replace

import numpy as np

from . import plots
from .kpi import aggregate, confidence_interval, print_table, run_replications, save_table
from .model import MallModel

# ---------------------------------------------------------------------------- scenarios
SCENARIOS = {
    "Base": {},
    "Weekday (demand x0.6)": {"demand_scale": 0.6},
    "Special event (demand x1.3)": {"demand_scale": 1.3},
    "More tables (200)": {"tables": 200},
    "Bigger parking (1100)": {"parking_stalls": 1100},
    "Impatient drivers": {"balk_probability": 0.7, "mean_patience": 3.0},
}

SCENARIO_KPIS = [
    "Arrivals",
    "P(arrival finds parking full)",
    "Balked (parking full) [%]",
    "Reneged (outside queue) [%]",
    "Mean sojourn time [min]",
    "90th percentile sojourn [min]",
    "Utilization parking",
    "Utilization tables",
    "P(tables full) [time]",
    "Diners blocked at counter [%]",
    "Mean wait at food counters [min]",
    "P(carts full) [time]",
]


def base_scenario(cfg, replications, output_dir, make_plots=True):
    print(f"Base scenario: {replications} replications")
    summaries, first_model, curves = run_replications(cfg, replications)
    aggregated = aggregate(summaries)
    print_table(aggregated, "KPIs of the base scenario")
    save_table(aggregated, os.path.join(output_dir, "kpis_base.csv"))
    if make_plots:
        plots.plot_layout(first_model, os.path.join(output_dir, "layout.png"))
        plots.plot_arrivals(first_model, os.path.join(output_dir, "arrivals.png"))
        plots.plot_time_series(first_model, os.path.join(output_dir, "time_series.png"))
        plots.plot_curves_ci(cfg, curves, os.path.join(output_dir, "time_series_ci.png"))
        plots.plot_utilization(aggregated, os.path.join(output_dir, "utilization.png"))
    return aggregated


def scenarios_experiment(cfg, replications, output_dir, make_plots=True):
    print(f"Scenarios: {len(SCENARIOS)} scenarios, {replications} replications each")
    results = {}
    for name, overrides in SCENARIOS.items():
        print(f"  {name}")
        summaries, _, _ = run_replications(replace(cfg, **overrides), replications, verbose=False)
        results[name] = aggregate(summaries)

    names = list(SCENARIOS)
    width = max(len(k) for k in SCENARIO_KPIS) + 2
    print()
    print(f"{'KPI (mean +/- 95% CI)':<{width}}" + "".join(f"{n[:22]:>26}" for n in names))
    for kpi in SCENARIO_KPIS:
        cells = "".join(f"{results[n][kpi][0]:>14.3f} +/- {results[n][kpi][1]:<7.3f}" for n in names)
        print(f"{kpi:<{width}}{cells}")

    with open(os.path.join(output_dir, "kpis_scenarios.csv"), "w", encoding="utf-8") as f:
        f.write("kpi," + ",".join(f"\"{n} mean\",\"{n} ci\"" for n in names) + "\n")
        for kpi in results[names[0]]:
            f.write(f"\"{kpi}\"," + ",".join(f"{results[n][kpi][0]},{results[n][kpi][1]}"
                                            for n in names) + "\n")
    print("Table saved to", os.path.join(output_dir, "kpis_scenarios.csv"))
    if make_plots:
        plots.plot_scenarios(results, ["P(arrival finds parking full)", "Mean sojourn time [min]",
                                       "P(tables full) [time]", "Mean wait at food counters [min]"],
                             os.path.join(output_dir, "scenarios.png"))
    return results


# ---------------------------------------------------------------------------- sweeps
def sweep(cfg, parameter, values, replications, kpis, output_dir, make_plots=True):
    # The same replication indices (same random streams) are used for every value:
    # common random numbers make the differences between values sharper.
    print(f"Sweep over {parameter}: {values}, {replications} replications each")
    results = {}
    for value in values:
        print(f"  {parameter} = {value}")
        summaries, _, _ = run_replications(replace(cfg, **{parameter: value}), replications, verbose=False)
        results[value] = aggregate(summaries)

    print()
    print(f"{parameter:>14} | " + " | ".join(f"{k[:30]:>30}" for k in kpis))
    for value in values:
        cells = [f"{results[value][k][0]:>18.4f} +/- {results[value][k][1]:<7.3f}" for k in kpis]
        print(f"{value:>14} | " + " | ".join(cells))
    if make_plots:
        plots.plot_sweep(parameter, values, results, kpis,
                         os.path.join(output_dir, f"sweep_{parameter}.png"))
    return results


def tables_experiment(cfg, replications, output_dir, make_plots=True):
    return sweep(cfg, "tables", [100, 125, 150, 175, 200, 250], replications,
                 ["P(tables full) [time]", "Diners blocked at counter [%]",
                  "Mean wait at food counters [min]", "Mean sojourn, food_court profile [min]"],
                 output_dir, make_plots)


def parking_experiment(cfg, replications, output_dir, make_plots=True):
    return sweep(cfg, "parking_stalls", [700, 800, 900, 1000, 1100, 1300], replications,
                 ["P(arrival finds parking full)", "Balked (parking full) [%]",
                  "Mean outside wait, cars that waited [min]", "Mean sojourn time [min]"],
                 output_dir, make_plots)


def demand_experiment(cfg, replications, output_dir, make_plots=True):
    return sweep(cfg, "demand_scale", [0.6, 0.8, 1.0, 1.2, 1.4], replications,
                 ["P(arrival finds parking full)", "P(tables full) [time]",
                  "Mean wait at food counters [min]", "Mean sojourn time [min]"],
                 output_dir, make_plots)


# ---------------------------------------------------------------------------- validation
def _print_check(name, values, expected=None):
    mean, half = confidence_interval(values)
    if expected is None:
        print(f"  {name:<52} {mean:>12.4f} +/- {half:<9.4f}")
    else:
        inside = "inside CI" if abs(mean - expected) <= half else "OUTSIDE CI"
        print(f"  {name:<52} {mean:>12.4f} +/- {half:<9.4f} expected {expected:<10.4f} {inside}")


def conservation_and_little(cfg, replications):
    # 1) Every arrival ends in exactly one final state and the system empties at the end.
    # 2) Little's law L = lambda * W on the whole system (holds exactly on every sample path
    #    that starts and ends empty) and on single resources, where W must equal the mean
    #    holding time given as input.
    # 3) Simulated arrivals and routing frequencies agree with the input parameters.
    print(f"\n[1] Conservation, Little's law and input consistency ({replications} replications)")
    checks = {k: [] for k in ["arrivals", "little_rel_error", "eating", "browsing", "payment",
                              "supermarket_share", "events"]}
    for r in range(replications):
        model = MallModel(cfg, replication=r).run()
        visitors, end = model.visitors, model.sim.now
        final = {"served", "balked", "reneged", "lost"}
        assert all(v.status in final for v in visitors), "a visitor did not reach a final state"
        assert model.present == 0, "the system is not empty at the end"
        for res in model.resources():
            assert res.busy == 0 and not res.queue and res.blocked == 0, f"{res.name} not empty at the end"

        # Little's law on the whole system
        L = model.present_ts.time_average(0, end)
        lam = len(visitors) / end
        W = np.mean([v.departure - v.arrival for v in visitors])
        checks["little_rel_error"].append(abs(L - lam * W) / L)

        # Little's law on single resources: W = L / throughput = mean holding time
        diners = sum(v.ate for v in visitors)
        checks["eating"].append(model.tables.busy_ts.time_average(0, end) * end / diners)
        shop_visits = sum(v.activities.count("shops") for v in visitors)
        shop_area = sum(s.busy_ts.time_average(0, end) for s in model.shops.values())
        checks["browsing"].append(shop_area * end / shop_visits)
        payments = sum(v.status == "served" for v in visitors)
        checks["payment"].append(model.payment.busy_ts.time_average(0, end) * end / payments)

        checks["arrivals"].append(len(visitors))
        entered = [v for v in visitors if v.status == "served"]
        checks["supermarket_share"].append(np.mean([v.profile == "supermarket" for v in entered]))
        checks["events"].append(model.sim.events_processed)

    print("  all visitors reached a final state, system and all resources empty at the end: OK")
    _print_check("Number of arrivals (integral of lambda(t))", checks["arrivals"],
                 cfg.demand_scale * sum(cfg.hourly_arrivals))
    _print_check("Little's law, relative error |L - lambda W| / L", checks["little_rel_error"])
    _print_check("Mean eating time from tables, L / throughput [min]", checks["eating"],
                 cfg.eating_time_mean)
    _print_check("Mean browsing time from shops, L / throughput [min]", checks["browsing"],
                 cfg.browse_time_mean)
    _print_check("Mean payment time from machines, L / throughput", checks["payment"],
                 cfg.payment_time_mean)
    _print_check("Share of supermarket profile", checks["supermarket_share"],
                 cfg.profile_probabilities["supermarket"])
    _print_check("Events processed per replication", checks["events"])


def uncongested_check(cfg, replications):
    # With practically unlimited capacities nobody may ever wait, be blocked or turned away.
    big = 10 ** 6
    free = replace(cfg, parking_stalls=big, carts=big, checkouts=big, shop_capacity=big,
                   food_counters=big, tables=big, payment_machines=big)
    print(f"\n[2] Uncongested case: all capacities = {big} ({replications} replications)")
    worst_wait, lost, blocked = 0.0, 0, 0
    for r in range(replications):
        model = MallModel(free, replication=r).run()
        worst_wait = max([worst_wait] + [max(res.waits, default=0) for res in model.resources()])
        lost += sum(v.status != "served" for v in model.visitors)
        blocked += sum(v.blocked or v.shops_skipped > 0 for v in model.visitors)
    print(f"  longest wait at any resource: {worst_wait} min, visitors lost: {lost}, "
          f"blocked or skipped: {blocked} -> {'OK' if worst_wait == 0 and lost == 0 and blocked == 0 else 'FAILED'}")


def erlang_b(servers, offered_load):
    # Erlang-B blocking probability by the stable recursion
    b = 1.0
    for k in range(1, servers + 1):
        b = offered_load * b / (k + offered_load * b)
    return b


def erlang_check(cfg, replications, hours=24, rate_per_hour=900, warmup_hours=4):
    # Idealized Markovian case: stationary Poisson arrivals and pure loss at the parking lot
    # (everybody leaves when it is full). The lot is then an M/G/K/K system whose blocking
    # probability is the Erlang-B formula (insensitive to the holding-time distribution).
    stationary = replace(cfg, hourly_arrivals=[rate_per_hour] * hours, demand_scale=1.0,
                         balk_probability=1.0)
    warmup = 60 * warmup_hours
    end = stationary.opening_minutes
    lam = rate_per_hour / 60

    print(f"\n[3] Erlang-B: lambda = {rate_per_hour} cars/h constant, K = {cfg.parking_stalls} stalls, "
          f"pure loss, {hours} h runs, first {warmup_hours} h discarded ({replications} replications)")
    simulated, time_full, predicted = [], [], []
    for r in range(replications):
        model = MallModel(stationary, replication=r).run()
        after = [v for v in model.visitors if v.arrival >= warmup]
        holding = np.mean([v.departure - v.parked for v in model.visitors
                           if v.status == "served" and v.parked >= warmup])
        simulated.append(np.mean([v.found_parking_full for v in after]))
        time_full.append(model.parking.busy_ts.fraction_at_least(cfg.parking_stalls, warmup, end))
        predicted.append(erlang_b(cfg.parking_stalls, lam * holding))
    _print_check("Simulated loss probability", simulated)
    _print_check("Time fraction parking full (PASTA: same as above)", time_full)
    _print_check("Erlang-B with the measured mean stall time", predicted)
    difference = np.array(simulated) - np.array(predicted)
    _print_check("Paired difference simulated - Erlang-B", difference, 0.0)


def validation(cfg, replications):
    print("Validation of the simulator")
    conservation_and_little(cfg, replications)
    uncongested_check(cfg, min(replications, 3))
    erlang_check(cfg, replications)
