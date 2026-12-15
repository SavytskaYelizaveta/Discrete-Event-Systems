# Commercial center simulator

A discrete-event simulation of a commercial and entertainment complex on a peak Saturday.
It covers the parking lot, concourse, supermarket, specialty shops, food court and exit.

## Project structure

```
commercial_center_simulator/
├── RVgenerator.py, main.py, RG_test.ipynb   # random variate generation assignment (LCG + tests)
├── run_simulation.py                         # command line entry point of the simulator
├── mall_sim/
│   ├── config.py        # all parameters (geometry, capacities, rates, distributions)
│   ├── rng.py           # Lehmer LCG streams + variates (inverse transform, convolution)
│   ├── engine.py        # event list, Resource (capacity + FIFO queue), time-weighted stats
│   ├── layout.py        # width x height rectangle split into nx x ny zones, walking times
│   ├── model.py         # visitor flow: parking -> concourse -> areas -> exit
│   ├── kpi.py           # KPIs of a run, replications, confidence intervals
│   ├── experiments.py   # base scenario, sensitivity sweeps, Erlang-B validation
│   └── plots.py         # layout map, congestion time series, utilization, sweeps
├── docs/
│   ├── 01_system_abstraction.md   # entities, stages, capacities, routing (assignment point 1)
│   ├── 02_markov_analysis.md      # CTMC hypotheses and what breaks them (assignment point 4)
│   └── 03_simulator_design.md     # data structures, FES, statistics, validation (report part i)
└── results/             # created by the runs: plots and KPI tables
```

## How to run

```
python run_simulation.py --experiment validate      # checks: conservation, Little's law, uncongested case, Erlang-B
python run_simulation.py                            # base scenario, 10 replications, KPIs + plots in results/
python run_simulation.py --experiment scenarios     # 6 named scenarios compared, with 95% CIs
python run_simulation.py --experiment tables        # influence of the number of tables
python run_simulation.py --experiment parking       # influence of the number of parking stalls
python run_simulation.py --experiment demand        # influence of the demand level
python run_simulation.py --experiment all           # everything (about 20 min with 10 replications)
python run_simulation.py --replications 20 --seed 7 --stalls 1000 --tables 180 --demand 1.2
```

## Random variate generator (main.py)

`main.py` runs `RVgenerator.py`. It generates N uniform numbers with the LCG, and from
them Log-Normal, Compound Poisson and Beta(2,2) samples. It then prints the chi-square
goodness-of-fit, serial and autocorrelation tests.

```
python main.py                          # tests only, printed in the terminal
python main.py --plot                   # also open the plots (close the first window to see the second)
python main.py --save-plot plots.png    # save plots_lcg.png (LCG tests) and plots.png (distributions)
python main.py --n 20000 --seed 7 --mu 0 --sigma 1 --lam 3 --mean-jump 1 --alpha 0.05 --save-plot plots.png
```

| Option | Meaning | Default |
|---|---|---|
| `--n` | number of uniform numbers | 10000 |
| `--seed` | LCG seed | 1 |
| `--mu`, `--sigma` | Log-Normal parameters | 0, 1 |
| `--lam`, `--mean-jump` | Compound Poisson rate and mean jump size | 3, 1 |
| `--alpha` | significance level of the tests | 0.05 |
| `--plot` / `--save-plot FILE` | show / save the plots | off |

