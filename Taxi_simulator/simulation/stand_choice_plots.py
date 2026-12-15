
from math import exp
from pathlib import Path


def save_stand_choice_plot(simulator, output_dir):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    max_distance = 3.0
    distances = [max_distance * i / 300 for i in range(301)]
    probabilities = [100.0 * 0.30 * simulator.stand_acceptance_probability(d)
                     for d in distances]
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(distances, probabilities, linewidth=2,
            label=r'$P(\mathrm{stand}\mid d)=0.30e^{-d/0.5}$')
    ax.set(xlabel='Shortest road distance to nearest taxi stand (km)',
           ylabel='Probability of walking to stand (%)',
           title='Distance-dependent willingness to walk to a taxi stand',
           xlim=(0, max_distance), ylim=(0, 32))
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    path = destination / 'stand_choice_probability.png'
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path
