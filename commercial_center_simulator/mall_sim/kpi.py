# Key performance indicators of one run, independent replications and confidence intervals.

import numpy as np
from scipy.stats import t as student_t

from .model import MallModel


def _mean(values):
    return float(np.mean(values)) if len(values) else float("nan")


def summarize(model):
    cfg = model.cfg
    T = cfg.opening_minutes             # time-based KPIs are measured over the opening hours
    visitors = model.visitors
    n = len(visitors)
    served = [v for v in visitors if v.status == "served"]
    sojourn = np.array([v.sojourn for v in served])
    waited_outside = [v.parked - v.arrival for v in served if v.found_parking_full]
    diners = [v for v in served if v.ate]

    def utilization(resource):
        return resource.busy_ts.time_average(0, T) / resource.capacity

    def p_full(resource):
        return resource.busy_ts.fraction_at_least(resource.capacity, 0, T)

    shops = list(model.shops.values())
    k = {}
    k["Arrivals"] = n
    k["Served visitors"] = len(served)
    k["Balked (parking full) [%]"] = 100 * sum(v.status == "balked" for v in visitors) / n
    k["Reneged (outside queue) [%]"] = 100 * sum(v.status == "reneged" for v in visitors) / n
    k["Lost (outside queue full) [%]"] = 100 * sum(v.status == "lost" for v in visitors) / n
    k["P(arrival finds parking full)"] = sum(v.found_parking_full for v in visitors) / n
    k["P(parking saturated) [time]"] = p_full(model.parking)
    k["Mean outside wait, cars that waited [min]"] = _mean(waited_outside)
    k["Mean sojourn time [min]"] = _mean(sojourn)
    k["90th percentile sojourn [min]"] = float(np.percentile(sojourn, 90)) if len(sojourn) else float("nan")
    for profile in cfg.profile_probabilities:
        values = [v.sojourn for v in served if v.profile == profile]
        k[f"Mean sojourn, {profile} profile [min]"] = _mean(values)

    k["Utilization parking"] = utilization(model.parking)
    k["Utilization carts"] = utilization(model.carts)
    k["Utilization checkouts"] = utilization(model.checkouts)
    k["Utilization shops (average)"] = float(np.mean([utilization(s) for s in shops]))
    k["Utilization food counters"] = utilization(model.counters)
    k["Utilization tables"] = utilization(model.tables)
    k["Utilization payment machines"] = utilization(model.payment)

    k["P(carts full) [time]"] = p_full(model.carts)
    k["P(tables full) [time]"] = p_full(model.tables)
    k["Counters blocked [share of capacity]"] = (
        model.counters.blocked_ts.time_average(0, T) / model.counters.capacity)
    k["Diners blocked at counter [%]"] = 100 * _mean([v.blocked for v in diners])
    k["Mean blocking time of blocked diners [min]"] = _mean([v.blocked_time for v in diners if v.blocked])
    k["Shop visits skipped (shop full) [per shopper]"] = _mean(
        [v.shops_skipped for v in served if v.visited_shops])

    k["Mean wait for a cart [min]"] = _mean(model.carts.waits)
    k["Mean wait at checkouts [min]"] = _mean(model.checkouts.waits)
    k["Mean wait at food counters [min]"] = _mean(model.counters.waits)
    k["Mean wait at payment [min]"] = _mean(model.payment.waits)
    return k


def curve_grid(cfg, step=5, tail=180):
    # Common time grid (minutes) on which every replication's curves are sampled
    return np.arange(0, cfg.opening_minutes + tail + step, step, dtype=float)


def sample_curves(model, grid):
    return {
        "Visitors in the system": model.present_ts.sample(grid),
        "Occupied parking stalls": model.parking.busy_ts.sample(grid),
        "Cars waiting outside": model.parking.queue_ts.sample(grid),
        "Carts in use": model.carts.busy_ts.sample(grid),
        "Occupied tables": model.tables.busy_ts.sample(grid),
        "Blocked food counters": model.counters.blocked_ts.sample(grid),
        "Queue at food counters": model.counters.queue_ts.sample(grid),
    }


def run_replications(cfg, replications, verbose=True):
    # Independent replications of the terminating simulation (one day, from empty to empty).
    # Each replication uses its own non-overlapping LCG streams, so the KPI values of the
    # replications are i.i.d. and a Student-t confidence interval can be built from them.
    summaries = []
    first_model = None
    grid = curve_grid(cfg)
    curves = {}
    for r in range(replications):
        model = MallModel(cfg, replication=r).run()
        summaries.append(summarize(model))
        for name, values in sample_curves(model, grid).items():
            curves.setdefault(name, []).append(values)
        if first_model is None:
            first_model = model
        if verbose:
            print(f"  replication {r + 1}/{replications}: {len(model.visitors)} arrivals, "
                  f"{model.sim.events_processed} events")
    curves = {name: np.array(rows) for name, rows in curves.items()}
    return summaries, first_model, (grid, curves)


def confidence_interval(values, level=0.95):
    values = np.array([x for x in values if not np.isnan(x)], dtype=float)
    if len(values) == 0:
        return float("nan"), float("nan")
    if len(values) == 1:
        return float(values[0]), float("nan")
    half_width = student_t.ppf((1 + level) / 2, len(values) - 1) * values.std(ddof=1) / np.sqrt(len(values))
    return float(values.mean()), float(half_width)


def aggregate(summaries, level=0.95):
    return {key: confidence_interval([s[key] for s in summaries], level) for key in summaries[0]}


def print_table(aggregated, title, level=0.95):
    width = max(len(key) for key in aggregated) + 2
    print()
    print(title)
    print("-" * (width + 30))
    print(f"{'KPI':<{width}}{'mean':>14}  {'+/- ' + str(int(level * 100)) + '% CI':>12}")
    print("-" * (width + 30))
    for key, (mean, half) in aggregated.items():
        print(f"{key:<{width}}{mean:>14.4f}  {half:>12.4f}")
    print("-" * (width + 30))


def save_table(aggregated, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("kpi,mean,ci_half_width\n")
        for key, (mean, half) in aggregated.items():
            f.write(f"\"{key}\",{mean},{half}\n")
