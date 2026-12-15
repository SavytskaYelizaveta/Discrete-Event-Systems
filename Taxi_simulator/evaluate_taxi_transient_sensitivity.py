"""
Methods:
- For each fleet and seed, run the stationary taxi simulator ONCE. Replay
  multiple online detectors on its 5-minute samples in chronological order.
  This tests thresholds without rerunning identical stochastic trajectories.
- The detector sees only past samples. Later holdout data never alter its choice.
- For prefixes of 3, 5, 10, 20, 30 ... runs and several observation horizons,
  estimate run-level Student-t 95% CIs, detection frequencies, and half-widths.
- Failed detections are excluded from post-warm-up averages, and their counts
  are always reported. 
"""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from evaluate_taxi_transient import (
    SequentialDetector, ci95, run_replication, run_metrics,
    holdout_validation, METRICS,
)

SETTINGS = {
    'default': (0.08, 0.06),
    'strict': (0.04, 0.03),
    'lenient': (0.12, 0.09),
}


def save_csv(path, rows, fieldnames):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def replay_online(run, args, availability_tol, occupied_tol, cutoff):
    
    detector = SequentialDetector(
        args.sample_minutes, args.window_minutes, args.min_warmup,
        availability_tol, args.consecutive, args.check_minutes, occupied_tol,
    )
    for s in run['samples']:
        if s['time'] > cutoff + 1e-8:
            break
        detector.observe(s['time'], s['availability'], s['occupied_fraction'])
    copied = dict(run)
    copied.update(warmup=detector.detected_at,
                  tolerance=availability_tol,
                  occupied_tolerance=occupied_tol)
    return copied


def reference_per_fleet(args, fleet, output):
    if not args.reference_runs:
        return None
    ref_args = SimpleNamespace(**vars(args))
    ref_args.taxis = fleet
    ref_args.horizon = args.reference_horizon
    ref_args.seed = args.seed + args.reference_seed_offset
    collected = []
    for j in range(args.reference_runs):
        result = run_replication(ref_args, j)
        m = run_metrics(result, args.reference_horizon,
                        forced_warmup=args.reference_burnin)
        collected.append({'fleet': fleet, 'seed': ref_args.seed + j, **m})
        print(f"  reference fleet={fleet} {j+1}/{args.reference_runs}", flush=True)
    return collected


def check_threshold_order(per_run_rows):
    paired = {}
    for row in per_run_rows:
        key = (row['fleet'], row['seed'], row['horizon_minutes'])
        group = paired.setdefault(key, {})
        name = row['setting']
        if name in group:
            raise AssertionError(f'Duplicate paired observation: {key} / {name}')
        group[name] = row

    output = []
    for (fleet, seed, horizon), variants in sorted(paired.items()):
        if set(variants) != set(SETTINGS):
            raise AssertionError(f'Missing threshold settings in {fleet=}, {seed=}, {horizon=}: {set(variants)}')
        times = {name: variants[name]['detected_at_minutes'] for name in SETTINGS}
        # None represents no declared warm-up by this time horizon.
        numeric = {name: float('inf') if val is None else float(val)
                   for name, val in times.items()}
        if not (numeric['lenient'] <= numeric['default'] <= numeric['strict']):
            raise AssertionError(
                'Threshold nesting violated on SAME taxi trajectory: '
                f'fleet={fleet}, seed={seed}, horizon={horizon}, '
                f'lenient={times["lenient"]}, default={times["default"]}, '
                f'strict={times["strict"]}. '
                'Check saved samples, pairing and online detector replay.'
            )
        output.append({
            'fleet': fleet, 'seed': seed, 'horizon_minutes': horizon,
            'lenient_detected_at': times['lenient'],
            'default_detected_at': times['default'],
            'strict_detected_at': times['strict'],
            'threshold_order_pass': True,
        })
    return output


def plot_detection(per_run_rows, output, earliest_allowed):
    
    horizon = max(r['horizon_minutes'] for r in per_run_rows)
    fleets = sorted(set(r['fleet'] for r in per_run_rows))
    settings = ['lenient', 'default', 'strict']  # weak -> strong
    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.7))
    for fleet in fleets:
        groups = {s: [r for r in per_run_rows if r['fleet'] == fleet
                      and r['setting'] == s and r['horizon_minutes'] == horizon]
                  for s in settings}
        x = list(range(len(settings)))
        counts = [sum(r['detected'] for r in groups[s]) for s in settings]
        attempted = [len(groups[s]) for s in settings]
        rates = [100*counts[i]/attempted[i] if attempted[i] else float('nan')
                 for i in range(len(settings))]
        pct_early = [100*sum(r['detected'] and abs(r['detected_at_minutes']-earliest_allowed)<1e-8
                             for r in groups[s])/counts[i] if counts[i] else float('nan')
                     for i, s in enumerate(settings)]
        medians = [median(r['detected_at_minutes'] for r in groups[s] if r['detected'])
                   if counts[i] else float('nan') for i, s in enumerate(settings)]
        line, = axes[0].plot(x, rates, 'o-', label=f'{fleet} taxis')
        c = line.get_color()
        axes[1].plot(x, pct_early, 'o-', color=c, label=f'{fleet} taxis')
        axes[2].plot(x, medians, 'o-', color=c, label=f'{fleet} taxis')
        for i in range(3):
            axes[0].annotate(f'{counts[i]}/{attempted[i]}', (i, rates[i]),
                             xytext=(0, 7), textcoords='offset points',
                             ha='center', fontsize=8, color=c)
    for ax, title, ylabel in zip(axes,
            ['Detection frequency', 'Detections at first eligible check', 'Median warm-up declaration'],
            ['Percent of attempted runs (%)', 'Percent of detections (%)', 'Simulated minutes']):
        ax.set_xticks(range(len(settings)), settings)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(alpha=.22)
    axes[0].set_ylim(-5, 112)
    axes[1].set_ylim(-5, 105)
    axes[0].legend()
    fig.suptitle('Paired online detector sensitivity — identical trajectories, nested thresholds')
    fig.tight_layout()
    fig.savefig(output/'detector_sensitivity.png', dpi=170)
    plt.close(fig)

def plot_precision(rows, output, args):
    full_h = max(r['horizon_minutes'] for r in rows)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for ax, metric in zip(axes, ('availability', 'waiting_minutes')):
        for fleet in args.fleets:
            for setting, style in (('default', '-'), ('strict', '--'), ('lenient', ':')):
                rr = sorted((r for r in rows if r['fleet'] == fleet and r['setting'] == setting
                             and r['metric'] == metric and r['horizon_minutes'] == full_h),
                            key=lambda r: r['replication_prefix'])
                xs = [r['replication_prefix'] for r in rr if r['ci_halfwidth'] is not None]
                ys = [r['ci_halfwidth'] for r in rr if r['ci_halfwidth'] is not None]
                if xs:
                    ax.plot(xs, ys, linestyle=style, marker='o',
                            label=f'{fleet} taxis · {setting}')
        ax.set_title(('Availability' if metric == 'availability' else 'Waiting time') + ' — 95% CI half-width')
        ax.set_xlabel('Independent simulated replications attempted')
        ax.set_ylabel('Fleet fraction' if metric == 'availability' else 'Minutes')
        ax.grid(alpha=.22)
    axes[0].legend(fontsize=7)
    fig.suptitle('CI half-width vs runs attempted (only detected runs contribute; see CSV for usable n)')
    fig.tight_layout()
    fig.savefig(output/'ci_precision_sensitivity.png', dpi=170)
    plt.close(fig)


def plot_reference(rows, output):
    full_n = max(r['replication_prefix'] for r in rows)
    full_h = max(r['horizon_minutes'] for r in rows)
    subset = [r for r in rows if r['replication_prefix'] == full_n and
              r['horizon_minutes'] == full_h and r['metric'] in ('availability', 'waiting_minutes')]
    if not any(r['reference_absolute_difference'] is not None for r in subset):
        return
    fig, axes = plt.subplots(1, 2, figsize=(11,4.2))
    for ax, metric in zip(axes, ('availability', 'waiting_minutes')):
        data = [r for r in subset if r['metric'] == metric]
        labels = [f"{r['fleet']} taxis\n{r['setting']}" for r in data]
        vals = [r['reference_absolute_difference'] if r['reference_absolute_difference'] is not None else float('nan') for r in data]
        ax.bar(range(len(vals)), vals)
        ax.set_xticks(range(len(vals)), labels, fontsize=8)
        ax.set_title('Availability' if metric == 'availability' else 'Waiting time')
        ax.set_ylabel('Absolute deviation from reference (fraction)' if metric == 'availability'
                      else 'Absolute deviation from reference (minutes)')
        ax.grid(axis='y', alpha=.2)
    fig.suptitle('Agreement with independent estimated reference (NOT known true bias)')
    fig.tight_layout()
    fig.savefig(output/'reference_error_sensitivity.png', dpi=170)
    plt.close(fig)


def evaluate(args):
    if args.runs < 2 or args.horizon <= 0 or args.sample_minutes <= 0:
        raise ValueError('runs must be >=2 and horizon/sample-minutes positive')
    if args.window_minutes <= 0 or args.check_minutes <= 0:
        raise ValueError('window and check durations must be positive')
    if args.reference_runs < 0 or args.reference_seed_offset <= args.runs:
        raise ValueError('reference seeds must not overlap primary seeds')
    if args.reference_runs and not 0 <= args.reference_burnin < args.reference_horizon:
        raise ValueError('reference burn-in must be shorter than reference horizon')
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    counts = sorted(set([2, 3, 5, 10, 20, 30, args.runs]) & set(range(2, args.runs + 1)))
    horizons = sorted(set(round(args.horizon * f / args.sample_minutes) * args.sample_minutes
                          for f in (0.75, 1.0)))
    horizons = [h for h in horizons if h > max(args.min_warmup, 2*args.window_minutes)]
    earliest = max(args.min_warmup, 2*args.window_minutes) + (args.consecutive-1)*args.check_minutes
    if not horizons or args.horizon < earliest:
        raise ValueError(f'horizon must permit a detection (at least {earliest} simulated minutes)')

    summary_rows = []
    per_run_rows = []
    ref_rows = []
    ref_stats = {}
    for fleet in args.fleets:
        print(f'\nFleet {fleet}: generating {args.runs} stationary taxi runs...', flush=True)
        base_args = SimpleNamespace(**vars(args))
        base_args.taxis = fleet
        simulations = []
        for j in range(args.runs):
            sim = run_replication(base_args, j)
            simulations.append(sim)
            print(f'  fleet={fleet} seed={sim["seed"]} {j+1}/{args.runs} demand={sim["demand_count"]}', flush=True)
        ref = reference_per_fleet(args, fleet, output)
        if ref is not None:
            ref_rows.extend(ref)
            ref_stats[fleet] = {metric: ci95([r[metric] for r in ref]) for metric in METRICS}

        # Each threshold experiment sees precisely the same taxi trajectories.
        for name, (tol_a, tol_u) in SETTINGS.items():
            for horizon in horizons:
                evaluated = []
                for original in simulations:
                    replayed = replay_online(original, args, tol_a, tol_u, horizon)
                    metric = run_metrics(replayed, horizon)
                    # Holdout validation may only use observations available by the
                    # analysis horizon, even though the base trajectory is longer.
                    holdout_run = dict(replayed)
                    holdout_run['samples'] = [s for s in replayed['samples']
                                              if s['time'] <= horizon + 1e-8]
                    holdout = holdout_validation(holdout_run, args.validation_minutes)
                    item = {'fleet': fleet, 'setting': name, 'tolerance': tol_a,
                            'occupied_tolerance': tol_u, 'seed': original['seed'],
                            'horizon_minutes': horizon,
                            'detected_at_minutes': replayed['warmup'],
                            'detected': replayed['warmup'] is not None,
                            **holdout, **metric}
                    evaluated.append(item)
                    per_run_rows.append(item)
                for n in counts:
                    subset = evaluated[:n]
                    detected = [r for r in subset if r['detected']]
                    detectable = len(detected)
                    
                    earliest_count = sum(abs(r['detected_at_minutes'] - earliest) < 1e-8
                                         for r in detected)
                    holdout_checked = [r for r in subset if r['holdout_status'] == 'evaluated']
                    holdout_passed = sum(r['holdout_pass'] is True for r in holdout_checked)
                    common = {
                        'fleet': fleet, 'setting': name,
                        'tolerance': tol_a, 'occupied_tolerance': tol_u,
                        'horizon_minutes': horizon, 'replication_prefix': n,
                        'n_detected': detectable, 'detection_fraction': detectable / n,
                        'earliest_allowed_minutes': earliest,
                        'earliest_count': earliest_count,
                        'earliest_fraction_of_detected': earliest_count / detectable if detectable else None,
                        'median_warmup_minutes': median(r['detected_at_minutes'] for r in detected) if detected else None,
                        'holdout_evaluated': len(holdout_checked),
                        'holdout_pass_fraction': holdout_passed / len(holdout_checked) if holdout_checked else None,
                    }
                    for metric in METRICS:
                        ci = ci95([r[metric] for r in subset])
                        benchmark = ref_stats.get(fleet, {}).get(metric, {})
                        benchmark_mean = benchmark.get('mean')
                        diff = (ci['mean'] - benchmark_mean if ci['mean'] is not None
                                and benchmark_mean is not None else None)
                        summary_rows.append({
                            **common, 'metric': metric, 'metric_label': METRICS[metric],
                            'ci_n_usable': ci['n'], 'mean': ci['mean'], 'sd': ci['sd'],
                            'ci_lower': ci['lower'], 'ci_upper': ci['upper'],
                            'ci_halfwidth': ci['halfwidth'],
                            'relative_ci_halfwidth': (ci['halfwidth'] / abs(ci['mean'])
                                                      if ci['halfwidth'] is not None and ci['mean'] != 0 else None),
                            'reference_mean': benchmark_mean,
                            'reference_ci_lower': benchmark.get('lower'),
                            'reference_ci_upper': benchmark.get('upper'),
                            'reference_signed_difference': diff,
                            'reference_absolute_difference': abs(diff) if diff is not None else None,
                        })
        print(f'  threshold replay completed for fleet={fleet}: {list(SETTINGS)}', flush=True)

    
    paired_checks = check_threshold_order(per_run_rows)
    save_csv(output/'paired_detector_checks.csv', paired_checks,
             ['fleet', 'seed', 'horizon_minutes', 'lenient_detected_at',
              'default_detected_at', 'strict_detected_at', 'threshold_order_pass'])
    with open(output/'threshold_order_checks.json', 'w', encoding='utf-8') as f:
        json.dump({'paired_trajectories_checked': len(paired_checks),
                   'violations': 0, 'all_checks_passed': True,
                   'condition': 'lenient_time <= default_time <= strict_time; no detection = infinity'}, f, indent=2)
    print(f'\nVerified {len(paired_checks)} paired seed/fleet/horizon comparisons: '
          'strict/default/lenient ordering PASSED.', flush=True)

    summaries = ['fleet', 'setting', 'tolerance', 'occupied_tolerance',
                 'horizon_minutes', 'replication_prefix', 'n_detected',
                 'detection_fraction', 'earliest_allowed_minutes', 'earliest_count',
                 'earliest_fraction_of_detected', 'median_warmup_minutes',
                 'holdout_evaluated', 'holdout_pass_fraction', 'metric', 'metric_label',
                 'ci_n_usable', 'mean', 'sd', 'ci_lower', 'ci_upper', 'ci_halfwidth',
                 'relative_ci_halfwidth', 'reference_mean', 'reference_ci_lower',
                 'reference_ci_upper', 'reference_signed_difference',
                 'reference_absolute_difference']
    save_csv(output/'sensitivity_summary.csv', summary_rows, summaries)
    save_csv(output/'sensitivity_by_run.csv', per_run_rows,
             ['fleet','setting','tolerance','occupied_tolerance','seed','horizon_minutes',
              'detected_at_minutes','warmup_minutes','detected','holdout_status','holdout_availability_diff',
              'holdout_occupied_diff','holdout_pass','availability','occupied','queue',
              'waiting_minutes','walking_minutes','n_waits','n_walks'])
    if ref_rows:
        save_csv(output/'independent_reference_by_run.csv', ref_rows,
                 ['fleet','seed','warmup_minutes','availability','occupied','queue',
                  'waiting_minutes','walking_minutes','n_waits','n_walks'])
    plot_detection(per_run_rows, output, earliest)
    plot_precision(summary_rows, output, args)
    plot_reference(summary_rows, output)
    with open(output/'sensitivity_experiment.json', 'w', encoding='utf-8') as f:
        json.dump({
            'configuration': vars(args),
            'detector_variants': SETTINGS,
            'tested_replication_prefixes': counts,
            'tested_horizons_minutes': horizons,
            'estimated_earliest_detection': earliest,
            'warnings': [
                'This tests a time-homogeneous taxi setup, not the original changing-demand day.',
                'All variants run sequentially on the same saved trajectory, using no future data.',
                'Nested threshold ordering is asserted for every paired seed/fleet/horizon.',
                'Detection success is NOT proof that a correct stationary distribution was reached.',
                'Missing detections are excluded from KPI CI averages; possible selection bias.',
                'Replications are approximated as independent via distinct pseudo-random seeds.',
                'Student-t intervals describe precision of run-level estimates, not accuracy or true coverage.',
                'Independent long-run reference is itself an uncertain estimate, not true ground truth.',
                'A CI including the reference point estimate is not a test of equality or coverage.',
                'Changing fleet size can change both steady-state performance and detector behavior.',
                'Waiting/ride metrics may be censored near the analysis horizon.',
            ],
        }, f, indent=2)
    print('\nFull-horizon / all-run detection comparison:')
    for fleet in args.fleets:
        for setting in SETTINGS:
            r = next(x for x in summary_rows if x['fleet'] == fleet and
                     x['setting'] == setting and x['metric'] == 'availability' and
                     x['horizon_minutes'] == max(horizons) and
                     x['replication_prefix'] == args.runs)
            half = r['ci_halfwidth']
            print(f'  {fleet} taxis {setting:7s}: detection={r["n_detected"]}/{args.runs}, '
                  f'median warm-up={r["median_warmup_minutes"]}, '
                  f'availability CI half-width={half if half is not None else "N/A"}', flush=True)
    print(f'\nSaved to {output.resolve()}')
    return summary_rows


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--runs', type=int, default=5)
    parser.add_argument('--horizon', type=float, default=480)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--fleets', type=str, default='15,20',
                        help='Comma-separated fleet sizes (default: 15,20)')
    parser.add_argument('--network-seed', type=int, default=7)
    parser.add_argument('--stand-capacity', type=int, default=12)
    parser.add_argument('--residential-rate', type=float, default=12)
    parser.add_argument('--centre-rate', type=float, default=24)
    parser.add_argument('--traffic-clock', default='2026-10-30T13:00:00')
    parser.add_argument('--enable-rebalance', action='store_true')
    parser.add_argument('--sample-minutes', type=float, default=5)
    parser.add_argument('--window-minutes', type=float, default=60)
    parser.add_argument('--min-warmup', type=float, default=120)
    parser.add_argument('--check-minutes', type=float, default=30)
    parser.add_argument('--consecutive', type=int, default=3)
    parser.add_argument('--validation-minutes', type=float, default=60)
    # Accepted to support the same args interface run_replication uses.
    parser.add_argument('--tolerance', type=float, default=0.08)
    parser.add_argument('--occupied-tolerance', type=float, default=0.06)
    parser.add_argument('--reference-runs', type=int, default=0)
    parser.add_argument('--reference-horizon', type=float, default=1440)
    parser.add_argument('--reference-burnin', type=float, default=720)
    parser.add_argument('--reference-seed-offset', type=int, default=100000)
    parser.add_argument('--output', default='results/transient_sensitivity')
    args = parser.parse_args(argv)
    try:
        args.fleets = sorted(set(int(v.strip()) for v in args.fleets.split(',')))
    except ValueError as exc:
        parser.error(f'Invalid --fleets: {exc}')
    if not args.fleets or min(args.fleets) < 1:
        parser.error('--fleets requires positive integers')
    return args


if __name__ == '__main__':
    evaluate(parse_args())
