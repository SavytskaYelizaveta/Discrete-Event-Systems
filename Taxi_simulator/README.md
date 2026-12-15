# Discrete-Event Taxi Simulation — Labs 2–4

We implemented the simulation of an urban taxi service on a directed 8 × 8 city network. The project models time-dependent passenger arrivals, app and taxi-stand requests, stochastic walking, dispatch and pickup, occupied journeys, interruptible empty returns, fleet rebalancing, and background road congestion. It also provides repeated-run KPI confidence intervals, demand and mobility analysis, queue/congestion comparisons, online initial-transient detection, and detector sensitivity experiments.

## 1. Quick start

Run all commands **from the project root**, the directory containing `main.py`.

```bash
python --version
python main.py list
python main.py simulation --horizon 1440 --seed 42
python main.py plots --horizon 1440 --seed 42
```


### Reproducibility and output

- `--seed 42` controls the demand and simulation pseudorandom streams; `--network-seed 7` controls the generated city network where supported.
- `--horizon` is measured in **simulated minutes**: `480` = 8 hours, `1440` = 24 hours.
- The baseline simulator uses **20 taxis** unless `--taxis` is provided.
- Network and passenger demand are generated **in memory**. XML input files are not required.
- The launcher creates `results/` automatically, but each experiment is responsible for creating its output files. Use distinct `--output` directories to avoid overwriting prior results.
- Results can change if the source files, random seeds, configuration, or dependency versions change. The commands below use the project options verified in the provided source snapshots.

## 2. Project organization

```text
TaxiSystem/
├── main.py                             # single command-line entry point, imports run()
├── generators/
│   ├── network_generator.py            # city network and taxi stands
│   ├── demand_generator.py             # non-homogeneous Poisson requests
│   └── plot_network.py                 # network visualization
├── simulation/
│   ├── __init__.py
│   ├── entities.py                     # passengers, taxis, stands and their state
│   ├── event.py                        # event representation, priorities and FES
│   ├── simulator.py                    # discrete-event loop, queue, dispatch, movements
│   ├── traffic.py                      # congestion-adjusted speeds/travel times
│   ├── utils.py                        # supporting path and utility routines
│   ├── arrival_plots.py
│   ├── walking_plots.py
│   ├── stand_choice_plots.py
│   └── trip_distance_plots.py
├── metrics/
│   └── metrics.py                      # simulation KPI counters and exports
├── evaluate_taxi_kpis.py              # independent-replication 95% CIs
├── validate_poisson_stationarity.py   # arrival-rate validation
├── analyze_mobility_stationarity.py   # demand/mobility analysis by time period
├── compare_congestion.py             # paired congestion ON/OFF comparison
├── plot_poisson_queue.py              # arrival and assignment-queue traces
├── plot_queue_no_congestion.py        # queue trace with congestion OFF
├── evaluate_taxi_transient.py         # online initial-transient detector
├── evaluate_taxi_transient_sensitivity.py # fleet/threshold analysis
├── tests/                              # unittest tests
└── results/                            # created when runs are executed
```

**Plotting and metrics modules are helpers, not independent programs.** Run them through their `main.py` commands below; do not try to execute `simulation/arrival_plots.py` or `metrics/metrics.py` directly.

## 3. Main simulation, individual plots and KPI metrics

### One full-day baseline run

```bash
python main.py simulation --taxis 20 --horizon 1440 --seed 42 --output results/baseline_20
```

Expected outputs in `results/baseline_20/` include `summary.json` and `events.csv`. The command also prints the summary in the terminal.

Equivalent (without a command name):

```bash
python main.py --taxis 20 --horizon 1440 --seed 42
```

### All standard figures at once

```bash
python main.py plots --taxis 20 --horizon 1440 --seed 42 --output results/main_plots
```

Expected figure files under `results/main_plots/`:

| Figure | Content |
|---|---|
| `city_network.png` | Directed city network and taxi stands |
| `arrival_rates.png` | Passenger arrival profile / observed demand |
| `walking_times.png` | Walking time distribution |
| `walking_rates.png` | Walking behavior and rates |
| `stand_choice_probability.png` | Stand-choice probability against distance |
| `trip_distance_distribution.png` | Passenger trip-distance distribution |

Related CSVs include `arrival_rate_profile.csv`, `arrival_counts_hourly.csv`, `passenger_walking.csv`, and `passenger_trip_distances.csv`. Exact plot and CSV availability depends on the local version of the plotting modules.

### Generate a specific figure

```bash
python main.py network-plot      --horizon 1440 --seed 42 --output results/network_plot
python main.py arrival-plot      --horizon 1440 --seed 42 --output results/arrival_plot
python main.py walking-plot      --horizon 1440 --seed 42 --output results/walking_plot
python main.py stand-choice-plot --horizon 1440 --seed 42 --output results/stand_choice_plot
python main.py trip-distance-plot --horizon 1440 --seed 42 --output results/trip_distance_plot
```

These commands each run the simulator and enable the specified plot function, rather than launching the plotting helper file as a standalone script.

### Metrics module

```bash
python main.py metrics --taxis 20 --horizon 1440 --seed 42 --output results/metrics_baseline
```

This runs the simulator and invokes `metrics/metrics.py` through the simulation. Look for:

- `results/metrics_baseline/summary.json` — requests, assigned/picked-up/completed trips, waiting and walking times, taxi availability, ride duration, total vehicle distance, occupied utilization, return trips and rebalances.
- `results/metrics_baseline/events.csv` — chronological simulation event records.

The `metrics` command does **not** mean a 30-run confidence interval; see `kpis` below.

## 4. Statistical evaluation: 24-hour nonstationary simulation

### 30 independent KPI replications and 95% CIs

```bash
python main.py kpis --runs 30 --horizon 1440 --taxis 20 --seed 42 --output results/kpi_evaluation
```

Outputs:

| Output | Meaning |
|---|---|
| `results/kpi_evaluation/kpi_replications.png` | Run-level KPI points, means and 95% confidence intervals |
| `results/kpi_evaluation/kpi_by_run.csv` | One KPI value per independent run |
| `results/kpi_evaluation/kpi_summary.csv` | Means, sample SDs and CI bounds |
| `results/kpi_evaluation/kpi_summary.json` | Configuration and summary statistics |

These intervals estimate **expected finite-horizon daily KPIs**; passenger demand and traffic conditions remain nonstationary during the day. They are **not** steady-state confidence intervals.

### Validate the non-homogeneous Poisson arrivals

```bash
python main.py poisson --runs 30 --seed 42 --output results/stationarity_analysis
```

Outputs include:

- `poisson_arrival_validation.png`
- `arrivals_hourly_by_run.csv`
- `arrivals_hourly_summary.csv`

This script regenerates 24-hour passenger demand across seeds; by default it does **not** run the full taxi simulation for every seed. To additionally execute all taxi dynamics (slower), use `--full-simulation`.

### Analyze passenger mobility by time of day

```bash
python main.py mobility --runs 30 --seed 42 --output results/mobility_stationarity
```

Outputs include:

- `mobility_stationarity.png`
- `mobility_by_run.csv`
- `mobility_by_period.csv`
- `mobility_passengers.csv`

This uses the network and passenger generators to examine origin shares, trip distance, taxi-stand choice and walking behavior. It does not need full taxi dispatch simulation.

## 5. Congestion and passenger-queue comparisons

### Congestion ON versus OFF

```bash
python main.py congestion
```

`compare_congestion.py` in the inspected project version uses a **fixed comparison** inside the file: 20 taxis, 480 minutes, seed 42, with the same network and demand inputs and congestion enabled or disabled. It currently **does not declare argparse options**; adding `--taxis` or `--horizon` to this particular command would not work unless you modify the script.

Outputs:

- `results/congestion_comparison.json` — paired KPI comparison.
- `results/with_congestion/summary.json` and `events.csv`.
- `results/without_congestion/summary.json` and `events.csv`.

This comparison script prints a KPI table; the inspected version does **not** save its own comparison PNG. For your report, use the results as a table, or plot them separately if desired.

### Passenger queue with congestion (plus Poisson-versus-Normal figure)

```bash
python main.py queue --horizon 480 --taxis 20 --seed 42 --output results/poisson_queue_analysis
```

Expected outputs:

- `results/poisson_queue_analysis/arrivals_taxi_availability_queue.png` — request arrivals, available taxis and the FIFO assignment queue.
- `results/poisson_queue_analysis/poisson_vs_normal.png` — Poisson count probabilities versus a Normal approximation.
- `results/poisson_queue_analysis/taxi_queue_trace.csv`.
- `results/poisson_queue_analysis/arrivals_by_interval.csv`.
- Also the normal simulation `summary.json` and `events.csv`.

The queue plot shows passengers **waiting for assignment**, not passengers already assigned or walking to a stand. For the queue chart alone, `--poisson-only` must **not** be supplied.

### Passenger queue without congestion

```bash
python main.py queue-no-congestion --horizon 480 --taxis 20 --seed 42 --output results/queue_no_congestion
```

Expected outputs:

- `results/queue_no_congestion/arrivals_taxi_availability_queue_no_congestion.png`.
- `results/queue_no_congestion/taxi_queue_trace_no_congestion.csv`.
- `results/queue_no_congestion/arrivals_by_interval_no_congestion.csv`.
- Also `summary.json` and `events.csv`.

For a fair visual comparison, use **identical** `--horizon`, `--taxis`, `--seed`, and `--start-datetime` options for both queue commands; only the congestion setting should change.

## 6. Lab 4: online transient detection and confidence intervals

### Main transient experiment: 20 taxis

```bash
python main.py transient --taxis 20 --runs 10 --horizon 480 --seed 42 --reference-runs 5 --reference-horizon 1440 --reference-burnin 720 --output results/transient_fleet20
```

### Alternative fleet sizes: 15 and 10 taxis

```bash
python main.py transient --taxis 15 --runs 10 --horizon 480 --seed 42 --reference-runs 5 --reference-horizon 1440 --reference-burnin 720 --output results/transient_fleet15

python main.py transient --taxis 10 --runs 10 --horizon 480 --seed 42 --reference-runs 5 --reference-horizon 1440 --reference-burnin 720 --output results/transient_fleet10
```

If the 15-taxi detector produces too few valid post-transient estimates to construct CIs, try a longer horizon:

```bash
python main.py transient --taxis 10 --runs 10 --horizon 960 --seed 42 --reference-runs 5 --reference-horizon 1440 --reference-burnin 720 --output results/transient_fleet10_long
```

### Transient plots and data

Look within the specified `--output` directory (e.g. `results/transient_fleet20/`):

| Figure | Interpretation |
|---|---|
| `transient_trajectory.png` | Online KPI trajectories and detected transient end |
| `detector_diagnostics.png` | Two-window differences versus stability thresholds |
| `synthetic_detector_validation.png` | Controlled tests of the detection logic |
| `ci_precision.png` | 95% CI half-width versus replication count and observation duration |
| `pointwise_95ci_band.png` | Pointwise, across-replication 95% CI bands over time |
| `reference_comparison.png` | Post-transient KPI estimates against independent longer-run references; requires `--reference-runs` > 0 |

Selected accompanying data files:

- `transient_by_run.csv`
- `online_samples.csv`
- `detector_checks.csv`
- `steady_kpi_summary.csv`
- `ci_precision_comparison.csv`
- `pointwise_95ci_band.csv`
- `detector_reliability_summary.csv`
- Reference CSVs when reference runs are enabled.

**Empty CI precision plots** can occur when fewer than two replications produce usable post-transient KPI values. Do not interpret an empty plot as proof that the underlying system is nonstationary.

### Detector sensitivity: multiple fleets and thresholds

```bash
python main.py sensitivity --runs 10 --horizon 480 --seed 42 --fleets 15,20 --output results/transient_sensitivity
```

To include the 10-taxi case:

```bash
python main.py sensitivity --runs 10 --horizon 480 --seed 42 --fleets 10,15,20 --output results/transient_sensitivity_10_15_20
```

For independent longer-run references in the sensitivity analysis:

```bash
python main.py sensitivity --runs 10 --horizon 480 --seed 42 --fleets 15,20 --reference-runs 5 --reference-horizon 1440 --reference-burnin 720 --output results/transient_sensitivity_reference
```

Output files include:

- `detector_sensitivity.png` — detection rates/times under lenient, default and strict thresholds.
- `ci_precision_sensitivity.png` — precision of post-transient estimates.
- `reference_error_sensitivity.png` — deviations from independent reference estimates when available.
- `sensitivity_summary.csv`, `sensitivity_by_run.csv`.
- `paired_detector_checks.csv`, `threshold_order_checks.json` — paired consistency checks.
- `sensitivity_experiment.json` — configuration and diagnostic warnings.

The script evaluates the three threshold settings on the **same saved trajectories** for a given fleet and seed. The order check asserts that stricter criteria do not produce an earlier detection on the same trajectory.

## 7. Automated tests

Run the full Python `unittest` suite:

```bash
python main.py tests
```

Run the most relevant individual test files:

```bash
python main.py test-exponential-arrivals
python main.py test-gamma-walking
python main.py test-interruptible-returns
```

These commands run `tests/test_exponential_arrivals.py`, `tests/test_gamma_walking.py`, and `tests/test_interruptible_returns.py` through unittest discovery. Other tests matching `tests/test_*.py` are included in the `tests` command. Keep the `tests/` directory if you want the professor to rerun validations.

## 8. Figure-to-command map for the report

| Report figure or table | Reproduction command | Output filename |
|---|---|---|
| City network | `python main.py network-plot --horizon 1440 --seed 42` | `results/city_network.png` |
| Arrival intensity profile | `python main.py arrival-plot --horizon 1440 --seed 42` | `results/arrival_rates.png` |
| Walking distributions | `python main.py walking-plot --horizon 1440 --seed 42` | `results/walking_times.png`, `walking_rates.png` |
| Stand choice | `python main.py stand-choice-plot --horizon 1440 --seed 42` | `results/stand_choice_probability.png` |
| Trip distances | `python main.py trip-distance-plot --horizon 1440 --seed 42` | `results/trip_distance_distribution.png` |
| Single-run KPI table | `python main.py metrics --horizon 1440 --seed 42` | `results/summary.json` |
| 30-run KPI means / CIs | `python main.py kpis --runs 30 --horizon 1440 --seed 42` | `results/kpi_evaluation/kpi_replications.png` |
| Arrival validation | `python main.py poisson --runs 30 --seed 42` | `results/stationarity_analysis/poisson_arrival_validation.png` |
| Mobility stationarity | `python main.py mobility --runs 30 --seed 42` | `results/mobility_stationarity/mobility_stationarity.png` |
| Congestion comparison table | `python main.py congestion` | `results/congestion_comparison.json` |
| Queue with congestion | `python main.py queue --horizon 480 --seed 42` | `results/poisson_queue_analysis/arrivals_taxi_availability_queue.png` |
| Queue without congestion | `python main.py queue-no-congestion --horizon 480 --seed 42` | `results/queue_no_congestion/arrivals_taxi_availability_queue_no_congestion.png` |
| Online transient trajectory | `python main.py transient --taxis 20 --runs 10 --horizon 480 --output results/transient_evaluation` | `results/transient_evaluation/transient_trajectory.png` |
| Stability diagnostics | Same transient command | `results/transient_evaluation/detector_diagnostics.png` |
| CI half-widths | Same transient command | `results/transient_evaluation/ci_precision.png` |
| Fleet/threshold sensitivity | `python main.py sensitivity --runs 10 --horizon 480 --fleets 15,20` | `results/transient_sensitivity/detector_sensitivity.png` |

Where commands above omit `--output`, the table uses each program's **verified default output folder**. Files are created on execution; they do not have to be included in the Python-only submission if the professor will regenerate them.

## 9. Finding outputs and CLI help

To show available launcher commands:

```bash
python main.py list
```

To show arguments for individual scripts:

```bash
python main.py --help
python main.py kpis --help
python main.py poisson --help
python main.py mobility --help
python main.py transient --help
python main.py sensitivity --help
python main.py queue --help
python main.py queue-no-congestion --help
```


