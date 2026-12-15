# Figures: map of the complex, time evolution of the congestion, KPIs, experiments.

import matplotlib

matplotlib.use("Agg")                 # figures are only saved to files
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle

ZONE_COLORS = {"concourse": "#e4e4e4", "supermarket": "#cfe8cf",
               "shops": "#d6e4f5", "food_court": "#f7d9a8"}
POINT_COLORS = {"supermarket": "#2e7d32", "shops": "#1f5fa8", "food_court": "#d9480f"}


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print("Plot saved to", path)


def plot_layout(model, path, max_points=4000):
    cfg, layout = model.cfg, model.layout
    fig, ax = plt.subplots(figsize=(13, 7))

    # Parking lot outside the building
    lot_top, lot_bottom = -0.08 * cfg.height, -0.45 * cfg.height     # scaled with the building
    pad = 0.02 * cfg.height
    ax.add_patch(Rectangle((0, lot_bottom), cfg.width, lot_top - lot_bottom,
                           facecolor="#f2f2f2", edgecolor="grey", hatch="//"))
    ax.text(cfg.width / 2, (lot_top + lot_bottom) / 2,
            f"PARKING LOT: {cfg.parking_stalls} stalls\n"
            f"access road queue <= {cfg.outside_queue_capacity} cars, "
            f"{int(cfg.balk_probability * 100)}% leave at once when full",
            ha="center", va="center", fontsize=10,
            bbox=dict(facecolor="white", edgecolor="grey"))

    capacity_text = {
        "concourse": "entrance / exit\n"
                     f"{cfg.payment_machines} payment machines",
        "supermarket": f"{cfg.carts} carts (shared)\n{cfg.checkouts} checkouts (shared)",
        "shops": f"capacity {cfg.shop_capacity}",
        "food_court": f"{cfg.food_counters} counters\n{cfg.tables} tables",
    }
    for zone in layout.zones:
        ax.add_patch(Rectangle((zone.x0, zone.y0), zone.x1 - zone.x0, zone.y1 - zone.y0,
                               facecolor=ZONE_COLORS[zone.kind], edgecolor="white", linewidth=3))
        ax.text(zone.x0 + pad, zone.y1 - pad, f"zone {zone.id} ({zone.kind.replace('_', ' ')})",
                va="top", fontsize=8, color="dimgrey")
        ax.text(zone.center[0], zone.y0 + 1.5 * pad, capacity_text[zone.kind],
                ha="center", va="bottom", fontsize=7, color="dimgrey")

    # Where the activities took place
    points = model.visit_points
    step = max(1, len(points) // max_points)
    for kind, color in POINT_COLORS.items():
        xy = np.array([(x, y) for x, y, k in points[::step] if k == kind])
        if len(xy):
            ax.scatter(xy[:, 0], xy[:, 1], s=3, alpha=0.45, color=color,
                       label=kind.replace("_", " "))

    ex, ey = layout.entrance
    ax.plot(ex, ey, "ks", markersize=10)
    ax.annotate("Entrance / Exit", (ex, ey), xytext=(ex, -2 * pad), ha="center", va="top", fontsize=9)
    ax.annotate("", xy=(ex - 0.07 * cfg.width, 0), xytext=(ex - 0.07 * cfg.width, lot_top), arrowprops=dict(arrowstyle="->"))
    ax.annotate("", xy=(ex + 0.07 * cfg.width, lot_top), xytext=(ex + 0.07 * cfg.width, 0), arrowprops=dict(arrowstyle="->"))

    ax.set_xlim(-2 * pad, cfg.width + 2 * pad)
    ax.set_ylim(lot_bottom - 2 * pad, cfg.height + 2 * pad)
    ax.set_aspect("equal")
    ax.set_xlabel("x [m]")
    ax.set_ylabel("y [m]")
    ax.set_title(f"Commercial complex {cfg.width:.0f} m x {cfg.height:.0f} m, "
                 f"{cfg.nx} x {cfg.ny} zones, and visitor activities (one replication)")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), markerscale=4, fontsize=8)
    _save(fig, path)


def plot_arrivals(model, path, bin_minutes=15):
    # Arrivals during one day: input rate lambda(t) and realized arrivals per interval,
    # split into cars that got a stall and cars turned away (balked, reneged, lost)
    cfg = model.cfg
    bins = np.arange(0, cfg.opening_minutes + bin_minutes, bin_minutes)
    to_rate = 60 / bin_minutes                      # count per interval -> cars per hour
    admitted = [v.arrival for v in model.visitors if v.status == "served"]
    turned_away = [v.arrival for v in model.visitors if v.status != "served"]
    admitted_counts, _ = np.histogram(admitted, bins=bins)
    turned_away_counts, _ = np.histogram(turned_away, bins=bins)
    left = cfg.opening_hour + bins[:-1] / 60
    width = bin_minutes / 60

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar(left, admitted_counts * to_rate, width=width, align="edge",
           color="#4c78a8", edgecolor="white", label="arrivals that parked")
    ax.bar(left, turned_away_counts * to_rate, width=width, align="edge",
           bottom=admitted_counts * to_rate, color="#e45756", edgecolor="white",
           label="arrivals turned away (parking full)")
    t = np.linspace(0, cfg.opening_minutes, 1000, endpoint=False)
    ax.step(cfg.opening_hour + t / 60, [model.arrival_rate(x) * 60 for x in t],
            where="post", color="black", linewidth=2, label="arrival rate lambda(t)")
    ax.set_xlabel("time of day [h]")
    ax.set_ylabel("cars per hour")
    ax.set_xticks(range(cfg.opening_hour, cfg.opening_hour + len(cfg.hourly_arrivals) + 1))
    ax.set_title(f"Arrivals during one day (one replication, {len(model.visitors)} cars, "
                 f"{bin_minutes}-min intervals)")
    ax.grid(axis="y", alpha=0.3)
    ax.legend()
    _save(fig, path)


def plot_time_series(model, path):
    cfg = model.cfg
    end = max(model.sim.now, cfg.opening_minutes)
    grid = np.linspace(0, end, 1000)
    hours = cfg.opening_hour + grid / 60

    fig, axes = plt.subplots(3, 2, figsize=(14, 11), sharex=True)
    axes = axes.flatten()

    # 1. Arrivals: rate profile and realized arrivals
    ax = axes[0]
    arrivals = np.array([v.arrival for v in model.visitors])
    bins = np.arange(0, cfg.opening_minutes + 15, 15)
    counts, _ = np.histogram(arrivals, bins=bins)
    ax.bar(cfg.opening_hour + bins[:-1] / 60, counts * 4, width=0.25, align="edge",
           alpha=0.5, label="realized (per 15 min, x4)")
    rate = [model.arrival_rate(t) * 60 for t in grid]
    ax.step(hours, rate, where="post", color="black", label="lambda(t)")
    ax.set_title("Arrivals [cars/hour]")
    ax.legend(fontsize=8)

    # 2. Parking
    ax = axes[1]
    ax.plot(hours, model.parking.busy_ts.sample(grid), label="occupied stalls")
    ax.axhline(cfg.parking_stalls, color="red", linestyle="--", label="capacity")
    ax.plot(hours, model.parking.queue_ts.sample(grid), label="cars waiting outside")
    ax.set_title("Parking lot")
    ax.legend(fontsize=8)

    # 3. Food court: tables, and the counters they block
    ax = axes[2]
    ax.plot(hours, model.tables.busy_ts.sample(grid), label="occupied tables")
    ax.axhline(cfg.tables, color="red", linestyle="--", label="tables")
    ax.set_title("Food court tables")
    ax.legend(fontsize=8)

    ax = axes[3]
    ax.plot(hours, model.counters.busy_ts.sample(grid), label="busy counters")
    ax.plot(hours, model.counters.blocked_ts.sample(grid), label="counters blocked (no table)")
    ax.plot(hours, model.counters.queue_ts.sample(grid), label="queue at counters")
    ax.axhline(cfg.food_counters, color="red", linestyle="--", label="counters")
    ax.set_title("Food court counters: backward blocking")
    ax.legend(fontsize=8)

    # 5. Supermarket
    ax = axes[4]
    ax.plot(hours, model.carts.busy_ts.sample(grid), label="carts in use")
    ax.axhline(cfg.carts, color="red", linestyle="--", label="carts")
    ax.plot(hours, model.carts.queue_ts.sample(grid), label="waiting for a cart")
    ax.plot(hours, model.checkouts.queue_ts.sample(grid), label="checkout queue")
    ax.set_title("Supermarket")
    ax.legend(fontsize=8)
    ax.set_xlabel("time of day [h]")

    # 6. Sojourn time by arrival hour (non-stationarity)
    ax = axes[5]
    served = [v for v in model.visitors if v.status == "served"]
    hour_of = np.array([int(v.arrival // 60) for v in served])
    sojourn = np.array([v.sojourn for v in served])
    mean_by_hour = [sojourn[hour_of == h].mean() if np.any(hour_of == h) else np.nan
                    for h in range(len(cfg.hourly_arrivals))]
    ax.bar(cfg.opening_hour + np.arange(len(mean_by_hour)), mean_by_hour, width=0.8,
           align="edge", alpha=0.7)
    ax.set_title("Mean sojourn time by arrival hour [min]")
    ax.set_xlabel("time of day [h]")

    fig.suptitle("Congestion over one day (one replication)", fontsize=13)
    _save(fig, path)


def plot_utilization(aggregated, path):
    keys = [k for k in aggregated if k.startswith("Utilization")]
    means = [aggregated[k][0] for k in keys]
    halves = [aggregated[k][1] for k in keys]
    labels = [k.replace("Utilization ", "") for k in keys]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(labels, means, yerr=halves, capsize=4, color="#4c78a8")
    ax.set_ylim(0, 1)
    ax.set_ylabel("time-average utilization (opening hours)")
    ax.set_title("Resource utilization, mean and 95% CI over replications")
    plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    _save(fig, path)


def plot_sweep(parameter, values, results, kpis, path):
    # Grid with two plots per row (4 KPIs -> 2 x 2)
    rows = int(np.ceil(len(kpis) / 2))
    fig, axes = plt.subplots(rows, 2, figsize=(11, 4.2 * rows))
    axes = np.atleast_1d(axes).flatten()
    for ax in axes[len(kpis):]:
        ax.axis("off")
    for ax, kpi in zip(axes, kpis):
        means = [results[v][kpi][0] for v in values]
        halves = [results[v][kpi][1] for v in values]
        ax.errorbar(values, means, yerr=halves, marker="o", capsize=4)
        ax.set_xlabel(parameter)
        ax.set_title(kpi, fontsize=10)
        ax.grid(alpha=0.3)
    _save(fig, path)


def plot_curves_ci(cfg, curves, path, level=0.95):
    # Mean over replications of each congestion curve, with a pointwise confidence band
    from scipy.stats import t as student_t

    grid, data = curves
    hours = cfg.opening_hour + grid / 60
    capacities = {"Occupied parking stalls": cfg.parking_stalls, "Carts in use": cfg.carts,
                  "Occupied tables": cfg.tables, "Blocked food counters": cfg.food_counters}
    names = list(data)
    fig, axes = plt.subplots(int(np.ceil(len(names) / 2)), 2, figsize=(14, 3.2 * np.ceil(len(names) / 2)),
                             sharex=True)
    axes = axes.flatten()
    for ax, name in zip(axes, names):
        rows = data[name]
        mean = rows.mean(axis=0)
        n = rows.shape[0]
        if n > 1:
            half = student_t.ppf((1 + level) / 2, n - 1) * rows.std(axis=0, ddof=1) / np.sqrt(n)
            # counts cannot be negative: the symmetric t-interval is clipped at 0
            ax.fill_between(hours, np.maximum(mean - half, 0), mean + half, alpha=0.3,
                            label=f"{int(level * 100)}% CI")
        ax.plot(hours, mean, label=f"mean of {n} replications")
        if name in capacities:
            ax.axhline(capacities[name], color="red", linestyle="--", label="capacity")
        ax.set_title(name, fontsize=10)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    for ax in axes[len(names):]:
        ax.axis("off")
    for ax in axes[len(names) - 2:len(names)]:
        ax.set_xlabel("time of day [h]")
        ax.tick_params(labelbottom=True)
    fig.suptitle("Congestion over the day: mean and confidence band over replications", fontsize=13)
    _save(fig, path)


def plot_scenarios(results, kpis, path):
    names = list(results)
    fig, axes = plt.subplots(1, len(kpis), figsize=(4.6 * len(kpis), 4.8))
    for ax, kpi in zip(np.atleast_1d(axes), kpis):
        means = [results[n][kpi][0] for n in names]
        halves = [results[n][kpi][1] for n in names]
        y = np.arange(len(names))
        ax.barh(y, means, xerr=halves, capsize=4, color="#4c78a8")
        ax.set_yticks(y)
        ax.set_yticklabels(names if ax is np.atleast_1d(axes)[0] else [""] * len(names), fontsize=8)
        ax.invert_yaxis()
        ax.set_title(kpi, fontsize=10)
        ax.grid(axis="x", alpha=0.3)
    fig.suptitle("Scenarios: mean and 95% CI over replications", fontsize=13)
    _save(fig, path)
