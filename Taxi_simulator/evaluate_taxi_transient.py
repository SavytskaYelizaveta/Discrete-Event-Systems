"""Online warm-up detection and steady-state confidence intervals for TaxiSystem.


This experiment is intentionally STATIONARY: constant area arrival intensities,
fixed road speeds. 

The sequential detector uses only observations collected so far; it is a
heuristic stability detector.
"""
import argparse
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import random
from statistics import mean, stdev, median
from types import SimpleNamespace

from generators.demand_generator import CITY_CENTRE_COORDS
from generators.network_generator import generate_network
from simulation import TaxiSimulator
from simulation.traffic import edge_speed

T95 = [None,12.706,4.303,3.182,2.776,2.571,2.447,2.365,2.306,2.262,
       2.228,2.201,2.179,2.160,2.145,2.131,2.120,2.110,2.101,2.093,
       2.086,2.080,2.074,2.069,2.064,2.060,2.056,2.052,2.048,2.045,2.042]


def t95(df):
    if df <= 30:
        return T95[df]
    z=1.959963984540054
    return z+(z**3+z)/(4*df)+(5*z**5+16*z**3+3*z)/(96*df**2)


def ci95(values):
    clean=[v for v in values if v is not None and math.isfinite(v)]
    n=len(clean)
    if not n:
        return {'n':0,'mean':None,'sd':None,'lower':None,'upper':None,'halfwidth':None}
    avg=mean(clean)
    if n==1:
        return {'n':1,'mean':avg,'sd':None,'lower':None,'upper':None,'halfwidth':None}
    sd=stdev(clean)
    half=t95(n-1)*sd/math.sqrt(n)
    return {'n':n,'mean':avg,'sd':sd,'lower':avg-half,'upper':avg+half,'halfwidth':half}


def csv_write(path, rows, columns):
    with open(path,'w',newline='',encoding='utf-8') as file:
        writer=csv.DictWriter(file,fieldnames=columns,extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def stationary_demand(graph, horizon, seed, residential_rate, centre_rate):
    """Two independent homogeneous Poisson streams, totals per area per hour."""
    nodes=list(graph.nodes)
    centre=[n for n in nodes if n.startswith('n') and
            tuple(map(int,n[1:].split('_'))) in CITY_CENTRE_COORDS]
    centre_set=set(centre)
    residential=[n for n in nodes if n not in centre_set]
    rng=random.Random(seed)
    events=[]
    for pool, rate in ((residential,residential_rate),(centre,centre_rate)):
        if not pool or rate <= 0:
            continue
        t=0.0
        while True:
            t+=rng.expovariate(rate/60)
            if t>=horizon:
                break
            origin=rng.choice(pool)
            destination=rng.choice([n for n in nodes if n!=origin])
            mode='stand' if rng.random()<0.30 else 'app'
            events.append((t,origin,destination,mode))
    events.sort(key=lambda row:row[0])
    return [{'id':f'P{i:06d}','time':round(t,5),'origin':o,'destination':d,'mode':m}
            for i,(t,o,d,m) in enumerate(events)]


def freeze_background_traffic(graph, clock):
    """Retain each road's type-specific speed at ONE clock time, for all t.

    When dynamic traffic is off, CityGraph uses travel time 60*d*C/speed_arg.
    For speed_arg=30, encode fixed road speed v as C=30/v. Multipliers
    below 1 are fine here: they represent roads faster than 30 km/h.
    """
    fixed=datetime.fromisoformat(clock)
    for edge, road in graph.road_data.items():
        effective_speed=edge_speed(road,fixed,taxi_count=0,taxi_effect=0.0,
                                  use_congestion=True)
        graph.congestion[edge]=30.0/effective_speed
    graph.use_dynamic_traffic=False
    graph.taxi_effect=0.0


class SequentialDetector:
    def __init__(self, sample, window, minimum, tolerance, consecutive,
                 check_minutes=30, occupied_tolerance=0.06):
        self.sample = sample
        self.window_n = round(window / sample)
        self.check_n = round(check_minutes / sample)
        if self.window_n < 2 or abs(self.window_n * sample - window) > 1e-7:
            raise ValueError('window-minutes must be an exact multiple of sample-minutes')
        if self.check_n < 1 or abs(self.check_n * sample - check_minutes) > 1e-7:
            raise ValueError('check-minutes must be an exact multiple of sample-minutes')
        if tolerance <= 0 or occupied_tolerance <= 0:
            raise ValueError('stability tolerances must be positive')
        self.minimum = minimum
        self.tolerance = tolerance
        self.occupied_tolerance = occupied_tolerance
        self.consecutive = consecutive
        self.values = []
        self.detected_at = None
        self.passing = 0
        self.checks = []

    def observe(self, t, availability, occupied_fraction):
        self.values.append((availability, occupied_fraction))
        n = self.window_n
        # Require complete adjacent windows AND the configured minimum.
        if (t + 1e-8 < self.minimum or len(self.values) < 2*n or
                len(self.values) % self.check_n != 0):
            return
        old = self.values[-2*n:-n]
        new = self.values[-n:]
        a_old = mean(v[0] for v in old)
        a_new = mean(v[0] for v in new)
        o_old = mean(v[1] for v in old)
        o_new = mean(v[1] for v in new)
        da = abs(a_new-a_old)
        do = abs(o_new-o_old)
        stable = da <= self.tolerance and do <= self.occupied_tolerance
        if self.detected_at is None:
            self.passing = self.passing + 1 if stable else 0
            if self.passing >= self.consecutive:
                self.detected_at = t
        self.checks.append({
            'time': t, 'older_mean': a_old, 'newer_mean': a_new,
            'absolute_difference': da, 'occupied_older_mean': o_old,
            'occupied_newer_mean': o_new, 'occupied_difference': do,
            'stable': stable, 'consecutive_passes': self.passing,
            'already_detected': self.detected_at is not None,
        })


class OnlineSampler:
    """Collect sample-time states as events happen.
    """
    def __init__(self, simulator, interval, detector):
        self.sim=simulator
        self.interval=interval
        self.detector=detector
        self.rows=[]
        self.next_sample=interval
        self.previous=self.snapshot()
        self.original=simulator.metrics.update_availability
        simulator.metrics.update_availability=self.on_update

    def snapshot(self):
        taxis=self.sim.taxis.values()
        fleet=len(self.sim.taxis)
        return (sum(t.state=='idle' for t in taxis)/fleet,
                sum(t.state=='occupied' for t in self.sim.taxis.values())/fleet,
                len(self.sim.pending))

    def sample(self,t,values):
        a,o,q=values
        self.rows.append({'time':round(t,8),'availability':a,
                          'occupied_fraction':o,'unassigned_queue':q})
        self.detector.observe(t,a,o)

    def on_update(self,t,taxis):
        while self.next_sample < t-1e-8:
            self.sample(self.next_sample,self.previous)
            self.next_sample+=self.interval
        self.original(t,taxis)
        self.previous=self.snapshot()
        if abs(self.next_sample-t)<=1e-8:
            self.sample(self.next_sample,self.previous)
            self.next_sample+=self.interval


def run_replication(args, replication):
    seed=args.seed+replication
    graph, stands=generate_network(seed=args.network_seed,
                                   stand_capacity=args.stand_capacity)
    freeze_background_traffic(graph,args.traffic_clock)
    demand=stationary_demand(graph,args.horizon,seed,args.residential_rate,args.centre_rate)
    sim=TaxiSimulator(graph,stands,fleet_size=args.taxis,horizon=args.horizon,
                      seed=seed,speed_kmh=30,enable_rebalance=args.enable_rebalance,
                      enable_congestion=True,stochastic_walking=True,
                      walking_shape=16.0,distance_choice_enabled=True)
    sim.add_demand(demand)
    detector=SequentialDetector(args.sample_minutes,args.window_minutes,
                                args.min_warmup,args.tolerance,args.consecutive,
                                args.check_minutes,args.occupied_tolerance)
    sampler=OnlineSampler(sim,args.sample_minutes,detector)
    sim.run()
    return {'replication':replication+1,'seed':seed,'warmup':detector.detected_at,
            'samples':sampler.rows,'checks':detector.checks,'passengers':sim.passengers,
            'demand_count':len(demand),
            'tolerance':args.tolerance,'occupied_tolerance':args.occupied_tolerance,
            'validation_minutes':args.validation_minutes,'consecutive':args.consecutive}


def holdout_validation(run, validation_minutes):
    w = run['warmup']
    if w is None:
        return {'holdout_status': 'not_detected', 'holdout_availability_diff': None,
                'holdout_occupied_diff': None, 'holdout_pass': None}
    first = [r for r in run['samples'] if w < r['time'] <= w+validation_minutes+1e-8]
    second = [r for r in run['samples']
              if w+validation_minutes < r['time'] <= w+2*validation_minutes+1e-8]
    interval = (run['samples'][1]['time']-run['samples'][0]['time']) if len(run['samples'])>1 else float('inf')
    expected = round(validation_minutes/interval) if interval>0 else 0
    if len(first)<expected or len(second)<expected:
        return {'holdout_status': 'insufficient_post_detection_data',
                'holdout_availability_diff': None,'holdout_occupied_diff': None,
                'holdout_pass': None}
    da=abs(mean(r['availability'] for r in first)-mean(r['availability'] for r in second))
    do=abs(mean(r['occupied_fraction'] for r in first)-mean(r['occupied_fraction'] for r in second))
    return {'holdout_status':'evaluated','holdout_availability_diff':da,
            'holdout_occupied_diff':do,
            'holdout_pass':da<=run['tolerance'] and do<=run['occupied_tolerance']}


def self_test_detector():
    """Reproducible synthetic checks of online detector behavior."""
    sample=5
    kwargs=dict(sample=sample,window=60,minimum=120,tolerance=.08,
                consecutive=3,check_minutes=30,occupied_tolerance=.06)
    stable=SequentialDetector(**kwargs)
    for minute in range(5,485,5):
        stable.observe(minute,.70,.18)
    assert stable.detected_at is not None, 'Stationary constant trace must eventually pass'

    shifted=SequentialDetector(**kwargs)
    for minute in range(5,485,5):
        
        value=(.9,.05) if minute<120 else (.4,.40)
        shifted.observe(minute,*value)
    assert shifted.detected_at is not None
    assert shifted.detected_at>stable.detected_at, 'Change point must delay detection'
    assert shifted.detected_at>=180, 'Must not accept across sharp regime change'

    drifting=SequentialDetector(**kwargs)
    for minute in range(5,485,5):
        drifting.observe(minute, .95-.0014*minute, .02+.0012*minute)
    # A substantial linear drift must not be classified as stable.
    assert drifting.detected_at is None, 'Persistent drift should fail stability checks'
    return {'constant_detection':stable.detected_at,
            'step_change_detection':shifted.detected_at,
            'drifting_detection':drifting.detected_at}


def warmup_at_cutoff(run,cutoff):
    w=run['warmup']
    return w if w is not None and w<cutoff else None


def run_metrics(run,cutoff,forced_warmup=None):
    
    warmup=(forced_warmup if forced_warmup is not None else warmup_at_cutoff(run,cutoff))
    if warmup is not None and warmup >= cutoff:
        warmup = None
    if warmup is None:
        return {'warmup_minutes':None,'availability':None,'occupied':None,
                'queue':None,'waiting_minutes':None,'walking_minutes':None,
                'n_waits':0,'n_walks':0}
    samples=[r for r in run['samples'] if warmup < r['time'] <=cutoff+1e-8]
    if not samples:
        return {'warmup_minutes':warmup,'availability':None,'occupied':None,
                'queue':None,'waiting_minutes':None,'walking_minutes':None,
                'n_waits':0,'n_walks':0}
    passengers=run['passengers'].values()
    waits=[p.picked_up_at-p.requested_at for p in passengers
           if p.requested_at>=warmup and p.picked_up_at is not None
           and p.picked_up_at<=cutoff]
    walks=[p.walk_duration_minutes for p in run['passengers'].values()
           if p.requested_at>=warmup and p.requested_at<cutoff
           and getattr(p,'walk_duration_minutes',None) is not None]
    return {'warmup_minutes':warmup,
            'availability':mean(s['availability'] for s in samples),
            'occupied':mean(s['occupied_fraction'] for s in samples),
            'queue':mean(s['unassigned_queue'] for s in samples),
            'waiting_minutes':mean(waits) if waits else None,
            'walking_minutes':mean(walks) if walks else None,
            'n_waits':len(waits),'n_walks':len(walks)}


METRICS={'availability':'Dispatchable fleet fraction',
         'occupied':'Occupied fleet fraction',
         'queue':'Unassigned passenger queue',
         'waiting_minutes':'Wait before pickup (minutes)',
         'walking_minutes':'Walk to stand (minutes)'}


def make_plot(run,output):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('Matplotlib not installed: skipping plot (CSV/JSON still saved)')
        return
    rows=run['samples']
    t=[r['time'] for r in rows]
    fig,axs=plt.subplots(2,1,figsize=(11,7),sharex=True)
    for ax,key,label in ((axs[0],'availability','Available taxi fraction'),
                         (axs[1],'unassigned_queue','Unassigned passenger queue')):
        ax.plot(t,[r[key] for r in rows],linewidth=1,alpha=.85,label='Online samples')
        ax.set_ylabel(label)
        ax.grid(alpha=.22)
        w=run['warmup']
        if w is not None:
            ax.axvspan(0,w,color='orange',alpha=.12,label='Warm-up')
            ax.axvspan(w,t[-1] if t else w,color='green',alpha=.08,label='Post-detection')
            ax.axvline(w,color='tab:red',linestyle='--',label=f'Detected at {w:g} min')
        ax.legend(loc='best',fontsize=8)
    axs[1].set_xlabel('Simulated minutes')
    fig.suptitle('Online transient detection (constant demand, frozen background traffic)')
    fig.tight_layout()
    fig.savefig(output/'transient_trajectory.png',dpi=150)
    plt.close(fig)



def make_detector_plot(run, output, tolerance, occupied_tolerance):
    
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return
    checks=run['checks']
    if not checks:
        return
    times=[c['time'] for c in checks]
    fig,axes=plt.subplots(3,1,figsize=(11,9),sharex=True)
    for ax,key,limit,label in (
        (axes[0],'absolute_difference',tolerance,'Availability: |recent mean - previous mean|'),
        (axes[1],'occupied_difference',occupied_tolerance,'Occupied fraction: |recent mean - previous mean|')
    ):
        ax.plot(times,[c[key] for c in checks],marker='o',lw=1.3,label='Observed difference')
        ax.axhline(limit,color='tab:red',ls='--',label=f'Threshold = {limit:g}')
        ax.set_ylabel(label)
        ax.grid(alpha=.23)
        ax.legend(fontsize=8)
    passes=[c['consecutive_passes'] for c in checks]
    axes[2].step(times,passes,where='post',lw=1.6,label='Consecutive passing checks')
    axes[2].axhline(run['consecutive'],color='gray',ls=':',alpha=.6,
                    label=f"Required passes = {run['consecutive']}")
    axes[2].set_ylabel('Passing checks')
    axes[2].set_xlabel('Simulated minutes')
    axes[2].grid(alpha=.23)
    w=run['warmup']
    if w is not None:
        for ax in axes:
            ax.axvline(w,color='tab:green',ls='--',label=f'Decision at {w:g} min')
            ax.axvspan(w,times[-1],color='tab:green',alpha=.06)
    axes[2].legend(fontsize=8)
    fig.suptitle('Causal warm-up decision: two KPIs and consecutive stability checks')
    fig.tight_layout()
    fig.savefig(output/'detector_diagnostics.png',dpi=150)
    plt.close(fig)


def make_synthetic_validation_plot(output):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return
    fig, axes=plt.subplots(3,1,figsize=(10,8),sharex=True)
    scenarios=(
        ('Constant regime',lambda t:(.70,.18)),
        ('Abrupt change at 120 min',lambda t:(.90,.05) if t<120 else (.40,.40)),
        ('Persistent linear drift',lambda t:(.95-.0014*t,.02+.0012*t)),
    )
    for ax,(name,func) in zip(axes,scenarios):
        detector=SequentialDetector(5,60,120,.08,3,30,.06)
        times=list(range(5,485,5))
        values=[]
        for t in times:
            a,o=func(t)
            detector.observe(t,a,o)
            values.append(a)
        ax.plot(times,values,lw=1.5,label='Synthetic taxi availability')
        if detector.detected_at is not None:
            ax.axvline(detector.detected_at,ls='--',color='tab:green',
                       label=f'Detected at {detector.detected_at:g} min')
        else:
            ax.text(.98,.82,'No detection',transform=ax.transAxes,ha='right',
                    bbox={'facecolor':'white','alpha':.8,'edgecolor':'none'})
        ax.set_title(name)
        ax.set_ylabel('Available fraction')
        ax.grid(alpha=.2)
        ax.legend(loc='lower left',fontsize=8)
    axes[-1].set_xlabel('Simulated minutes')
    fig.suptitle('Controlled detector checks: known stable, change-point, and drifting signals')
    fig.tight_layout()
    fig.savefig(output/'synthetic_detector_validation.png',dpi=150)
    plt.close(fig)


def make_precision_plot(rows, output):
    
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for metric in ('availability', 'waiting_minutes'):
        for cutoff in sorted(set(row['cutoff_minutes'] for row in rows)):
            chosen = [row for row in rows if row['metric'] == metric
                      and row['cutoff_minutes'] == cutoff and row['halfwidth'] is not None]
            if chosen:
                axes[0 if metric == 'availability' else 1].plot(
                    [r['runs'] for r in chosen], [r['halfwidth'] for r in chosen],
                    'o-', label=f'{cutoff:g} min')
    axes[0].set_title('Taxi availability CI halfwidth')
    axes[0].set_ylabel('Fraction of taxis')
    axes[1].set_title('Passenger waiting CI halfwidth')
    axes[1].set_ylabel('Minutes')
    for ax in axes:
        ax.set_xlabel('Independent replications')
        ax.grid(alpha=.25)
        handles, labels=ax.get_legend_handles_labels()
        if handles:
            ax.legend(fontsize=8)
    fig.suptitle('95% CI precision vs number of runs and observation duration')
    fig.tight_layout()
    fig.savefig(output/'ci_precision.png', dpi=150)
    plt.close(fig)



def make_pointwise_band(runs, output):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    if not runs:
        return []
    by_time = {}
    for run in runs:
        for row in run['samples']:
            t = row['time']
            by_time.setdefault(t, {'availability': [], 'occupied_fraction': []})
            for key in ('availability', 'occupied_fraction'):
                by_time[t][key].append(row[key])
    band_rows = []
    times = sorted(by_time)
    fig, axs = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for ax, key, label in zip(axs, ('availability', 'occupied_fraction'),
                              ('Available taxi fraction', 'Occupied taxi fraction')):
        center, lower, upper = [], [], []
        for t in times:
            vals = by_time[t][key]
            stats = ci95(vals)
            center.append(stats['mean'])
            lower.append(float('nan') if stats['lower'] is None else stats['lower'])
            upper.append(float('nan') if stats['upper'] is None else stats['upper'])
            band_rows.append({'time': t, 'metric': key, **stats})
        ax.plot(times, center, color='tab:blue', linewidth=1.9,
                label=f'Mean across {len(runs)} independent runs')
        if len(runs) > 1:
            ax.fill_between(times, lower, upper, color='tab:blue', alpha=.23,
                            label='Pointwise 95% CI for mean')
        endpoints = [r['warmup'] for r in runs if r['warmup'] is not None]
        if endpoints:
            lo, hi = min(endpoints), max(endpoints)
            if hi > lo:
                ax.axvspan(lo, hi, color='tab:orange', alpha=.12,
                           label='Range of online warm-up detections')
            ax.axvline(median(endpoints), color='tab:orange', linestyle='--',
                       label=f'Median detection: {median(endpoints):g} min')
        ax.set_ylabel(label)
        ax.grid(alpha=.20)
        ax.legend(fontsize=8, loc='best')
    axs[-1].set_xlabel('Simulated minutes (aligned across runs)')
    fig.suptitle('Time-aligned mean fleet state and pointwise 95% confidence intervals')
    fig.tight_layout()
    fig.savefig(output/'pointwise_95ci_band.png', dpi=160)
    plt.close(fig)
    return band_rows


def run_reference_experiment(args, output):
    
    if args.reference_runs == 0:
        return None
    reference_args = SimpleNamespace(**vars(args))
    reference_args.horizon = args.reference_horizon
    reference_args.seed = args.seed + args.reference_seed_offset
    rows = []
    for i in range(args.reference_runs):
        run = run_replication(reference_args, i)
        stats = run_metrics(run, args.reference_horizon,
                            forced_warmup=args.reference_burnin)
        rows.append({'replication': i+1, 'seed': reference_args.seed+i,
                     'reference_burnin': args.reference_burnin,
                     'reference_horizon': args.reference_horizon, **stats})
        print(f"Reference {i+1}/{args.reference_runs}: "
              f"seed={reference_args.seed+i}, availability={stats['availability']}, "
              f"occupied={stats['occupied']}", flush=True)
    csv_write(output/'reference_by_run.csv', rows,
              ['replication','seed','reference_burnin','reference_horizon',
               'warmup_minutes'] + list(METRICS) + ['n_waits','n_walks'])
    reference = []
    for key, label in METRICS.items():
        reference.append({'metric': key, 'label': label,
                          **ci95([r[key] for r in rows])})
    csv_write(output/'reference_kpi_summary.csv', reference,
              ['metric','label','n','mean','sd','lower','upper','halfwidth'])
    return reference


def compare_against_reference(summary, reference, output):
    if reference is None:
        return None
    ref = {r['metric']: r for r in reference}
    rows = []
    for row in summary:
        other = ref[row['metric']]
        a, b = row['mean'], other['mean']
        rows.append({'metric': row['metric'], 'label': row['label'],
                     'detected_mean': a, 'detected_ci_lower': row['lower'],
                     'detected_ci_upper': row['upper'],
                     'reference_mean': b, 'reference_ci_lower': other['lower'],
                     'reference_ci_upper': other['upper'],
                     'difference_from_reference': a-b if a is not None and b is not None else None,
                     'reference_mean_inside_ci': (row['lower']<=b<=row['upper']
                           if row['lower'] is not None and b is not None else None),
                     'n_detected': row['n'], 'n_reference': other['n']})
    csv_write(output/'reference_comparison.csv', rows,
              ['metric','label','detected_mean','detected_ci_lower',
               'detected_ci_upper','reference_mean','reference_ci_lower',
               'reference_ci_upper','difference_from_reference',
               'reference_mean_inside_ci','n_detected','n_reference'])
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return rows
    fig, axs = plt.subplots(2, 2, figsize=(12, 8))
    selected = ('availability','occupied','waiting_minutes','walking_minutes')
    for ax, key in zip(axs.flat, selected):
        row = next(r for r in rows if r['metric'] == key)
        for y, prefix, color, name in ((1,'detected','tab:blue','Online warm-up'),
                                       (0,'reference','tab:orange','Long-run reference')):
            val = row[f'{prefix}_mean']
            low = row[f'{prefix}_ci_lower']
            high = row[f'{prefix}_ci_upper']
            if val is None:
                continue
            ax.plot(val, y, marker='o', color=color, markersize=7)
            if low is not None and high is not None:
                ax.plot([low, high], [y,y], color=color, linewidth=4,
                        solid_capstyle='round')
        ax.set_yticks([0,1],['Reference','Detected'])
        ax.set_ylim(-.55,1.55)
        ax.set_xlabel(row['label'])
        ax.grid(axis='x',alpha=.2)
    fig.suptitle('Post-warm-up estimates vs independent long-run benchmark (95% CIs)')
    fig.tight_layout()
    fig.savefig(output/'reference_comparison.png', dpi=160)
    plt.close(fig)
    return rows


def make_reliability_summary(rows, args, output, comparison):
    detected = [r for r in rows if r['warmup_minutes'] is not None]
    earliest = max(args.min_warmup, 2*args.window_minutes) + \
               (args.consecutive-1)*args.check_minutes
    metrics = [
        {'measure':'runs_total','value':len(rows)},
        {'measure':'detections','value':len(detected)},
        {'measure':'detection_fraction','value':len(detected)/len(rows)},
        {'measure':'earliest_allowed_minutes_approx','value':earliest},
        {'measure':'detections_at_earliest_allowed','value':sum(abs(r['warmup_minutes']-earliest)<1e-6 for r in detected)},
        {'measure':'mean_detected_warmup_minutes','value':mean(r['warmup_minutes'] for r in detected) if detected else None},
        {'measure':'holdout_evaluated','value':sum(r['holdout_status']=='evaluated' for r in rows)},
        {'measure':'holdout_passes','value':sum(r['holdout_pass'] is True for r in rows)},
    ]
    if comparison is not None:
        metrics.append({'measure':'reference_metrics_with_mean_inside_detector_CI',
                        'value':sum(r['reference_mean_inside_ci'] is True for r in comparison)})
        metrics.append({'measure':'reference_metrics_compared',
                        'value':sum(r['reference_mean_inside_ci'] is not None for r in comparison)})
    csv_write(output/'detector_reliability_summary.csv', metrics, ['measure','value'])
    return dict((r['measure'],r['value']) for r in metrics)


def evaluate(args):
    if args.runs<1 or args.horizon<=0 or args.taxis<1 or args.sample_minutes<=0:
        raise ValueError('runs, horizon, taxis and sample-minutes must be positive')
    if args.residential_rate<0 or args.centre_rate<0:
        raise ValueError('arrival rates must be nonnegative')
    if (args.min_warmup<0 or args.consecutive<1 or not 0<args.tolerance<1
            or not 0<args.occupied_tolerance<1 or args.check_minutes<=0
            or args.validation_minutes<=0):
        raise ValueError('invalid detector parameters')
    if args.horizon<=args.min_warmup+args.sample_minutes:
        raise ValueError('horizon must exceed min-warmup by at least two sample intervals')
    if args.reference_runs<0 or args.reference_horizon<=0 or args.reference_burnin<0:
        raise ValueError('invalid reference experiment settings')
    if args.reference_runs and args.reference_burnin>=args.reference_horizon:
        raise ValueError('reference-burnin must be shorter than reference-horizon')
    if args.reference_runs and args.reference_seed_offset<args.runs:
        raise ValueError('reference seeds must not overlap original run seeds')
    out=Path(args.output)
    out.mkdir(parents=True,exist_ok=True)
    synthetic_checks=self_test_detector()
    print('Synthetic detector tests passed:',synthetic_checks,flush=True)
    runs=[]
    row_metrics=[]
    sample_rows=[]
    check_rows=[]
    for i in range(args.runs):
        run=run_replication(args,i)
        runs.append(run)
        data=run_metrics(run,args.horizon)
        validation=holdout_validation(run,args.validation_minutes)
        row_metrics.append({'replication':run['replication'],'seed':run['seed'],
                            'demand_count':run['demand_count'],**data,**validation})
        sample_rows.extend({'replication':run['replication'],**r} for r in run['samples'])
        check_rows.extend({'replication':run['replication'],**r} for r in run['checks'])
        print(f"Run {i+1}/{args.runs}: seed={run['seed']}, arrivals={run['demand_count']}, "
              f"warm-up={'not detected' if run['warmup'] is None else str(round(run['warmup'],1))+' min'}, "
              f"available={data['availability']}, holdout={validation['holdout_status']}"
              f"/{validation['holdout_pass']}",flush=True)

    csv_write(out/'transient_by_run.csv',row_metrics,
              ['replication','seed','demand_count','warmup_minutes']+
              list(METRICS)+['n_waits','n_walks','holdout_status',
                             'holdout_availability_diff','holdout_occupied_diff','holdout_pass'])
    csv_write(out/'online_samples.csv',sample_rows,
              ['replication','time','availability','occupied_fraction','unassigned_queue'])
    csv_write(out/'detector_checks.csv',check_rows,
              ['replication','time','older_mean','newer_mean','absolute_difference',
               'occupied_older_mean','occupied_newer_mean','occupied_difference',
               'stable','consecutive_passes','already_detected'])
    make_plot(runs[0],out)
    band_rows=make_pointwise_band(runs,out)
    csv_write(out/'pointwise_95ci_band.csv',band_rows,
              ['time','metric','n','mean','sd','lower','upper','halfwidth'])
    make_detector_plot(runs[0],out,args.tolerance,args.occupied_tolerance)
    make_synthetic_validation_plot(out)

    summary=[]
    ci_rows=[]
    for key,label in METRICS.items():
        stats=ci95([row[key] for row in row_metrics])
        summary.append({'metric':key,'label':label,**stats})

    run_counts=sorted(set([2,3,5,10,20,30,args.runs]) & set(range(2,args.runs+1)))
    lengths=sorted(set([round(args.horizon*f/args.sample_minutes)*args.sample_minutes
                        for f in (.5,.75,1.0)]))
    for cutoff in lengths:
        if cutoff<=args.min_warmup:
            continue
        for n in run_counts:
            values=[run_metrics(r,cutoff) for r in runs[:n]]
            for key in METRICS:
                ci_rows.append({'cutoff_minutes':cutoff,'runs':n,'metric':key,
                                **ci95([v[key] for v in values])})
    csv_write(out/'steady_kpi_summary.csv',summary,
              ['metric','label','n','mean','sd','lower','upper','halfwidth'])
    csv_write(out/'ci_precision_comparison.csv',ci_rows,
              ['cutoff_minutes','runs','metric','n','mean','sd','lower','upper','halfwidth'])
    make_precision_plot(ci_rows,out)
    reference=run_reference_experiment(args,out)
    comparison=compare_against_reference(summary,reference,out)
    reliability=make_reliability_summary(row_metrics,args,out,comparison)
    with open(out/'experiment_summary.json','w',encoding='utf-8') as file:
        json.dump({'configuration':vars(args),'warmup_detection':'online_two_window_stability_heuristic',
                   'synthetic_detector_checks':synthetic_checks,
                   'holdout_validation':{'evaluated':sum(r['holdout_status']=='evaluated' for r in row_metrics),
                                         'passed':sum(r['holdout_pass'] is True for r in row_metrics)},
                   'warnings':['Stability detection is heuristic, not proof of steady state.',
                               'Holdout checks are descriptive (correlated observations); passing is not proof of stationarity.',
                               'CIs quantify between-replication uncertainty, not detector bias.',
                               'Finite-horizon waiting averages can be right-censored.',
                               'Overlapping detector checks do not provide formal type-I error control.',
                               'Reference means are estimated, not known true steady-state means.',
                               'Agreement with a reference is NOT empirical 95% CI coverage.',
                               'Pointwise time-aligned intervals do not provide simultaneous 95% coverage.'],
                   'reference_study': {'enabled': args.reference_runs>0,
                                        'reference_kpis':reference,
                                        'comparison':comparison},
                   'reliability_summary':reliability,
                   'stationary_kpis':summary,'detection_count':sum(r['warmup'] is not None for r in runs)},
                  file,indent=2)
    print(f"\nDetected warm-up in {sum(r['warmup'] is not None for r in runs)}/{len(runs)} runs")
    for row in summary:
        print(f"  {row['label']}: " +
              (f"{row['mean']:.4f}, 95% CI [{row['lower']:.4f}, {row['upper']:.4f}] (n={row['n']})"
               if row['lower'] is not None else f"{row['mean']} (n={row['n']}, CI unavailable)"))
    earliest=(max(args.min_warmup,2*args.window_minutes)
              + (args.consecutive-1)*args.check_minutes)
    if row_metrics and all(row['warmup_minutes'] == earliest for row in row_metrics):
        print('CAUTION: All warm-up decisions occur at the earliest allowed check; '	
              'test stricter thresholds and longer runs before claiming convergence.')
    print(f"Holdout validation: {sum(r['holdout_pass'] is True for r in row_metrics)} passed / "
          f"{sum(r['holdout_status']=='evaluated' for r in row_metrics)} evaluated; "
          f"{sum(r['holdout_status']!='evaluated' for r in row_metrics)} insufficient/undetected")
    print(f'\nResults: {out.resolve()}')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runs',type=int,default=3)
    p.add_argument('--horizon',type=float,default=480,
                   help='Simulated minutes; try 480 first, then 1440 or longer')
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--taxis',type=int,default=20)
    p.add_argument('--network-seed',type=int,default=7)
    p.add_argument('--stand-capacity',type=int,default=12)
    p.add_argument('--residential-rate',type=float,default=12,
                   help='Constant region-wide arrivals per hour')
    p.add_argument('--centre-rate',type=float,default=24,
                   help='Constant region-wide arrivals per hour')
    p.add_argument('--traffic-clock',default='2026-10-30T13:00:00',
                   help='Road speed frozen at this weekday/clock time')
    p.add_argument('--enable-rebalance',action='store_true',
                   help='Optional; off by default to avoid cumulative-demand adaptation')
    p.add_argument('--sample-minutes',type=float,default=5)
    p.add_argument('--window-minutes',type=float,default=60)
    p.add_argument('--min-warmup',type=float,default=120)
    p.add_argument('--tolerance',type=float,default=0.08,
                   help='Max difference in mean available fleet fraction between two windows')
    p.add_argument('--occupied-tolerance',type=float,default=0.06,
                   help='Allowed mean difference for occupied taxi fraction')
    p.add_argument('--check-minutes',type=float,default=30,
                   help='How often to check two full windows (must be a sample multiple)')
    p.add_argument('--validation-minutes',type=float,default=60,
                   help='Length of EACH of two post-decision holdout blocks')
    p.add_argument('--consecutive',type=int,default=3,
                   help='Consecutive stable online checks before declaring warm-up over')
    p.add_argument('--reference-runs',type=int,default=0,
                   help='Extra long stationary replications (0 skips expensive reference study)')
    p.add_argument('--reference-horizon',type=float,default=960,
                   help='Duration of each independent long-run reference')
    p.add_argument('--reference-burnin',type=float,default=480,
                   help='Pre-specified burn-in excluded from reference results')
    p.add_argument('--reference-seed-offset',type=int,default=100000,
                   help='Distinct seed range for reference runs')
    p.add_argument('--output',default='results/transient_evaluation')
    evaluate(p.parse_args())


if __name__=='__main__':
    main()
