import argparse
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generators.network_generator import generate_network


def plot_network(output='results/city_network.png', show=False, graph=None, stands=None):
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    if graph is None:
        graph, stands = generate_network()
    if stands is None:
        raise ValueError("Stand specifications required")
    G = list(graph.nodes)
    edges = list(graph.road_data)
    positions = {n: (float(n.split('_')[0][1:]), float(n.split('_')[1])) for n in G}
    stand_nodes = {node for _, node, _ in stands}
    centre_nodes = {n for n in G if (int(n[1:].split('_')[0]), int(n.split('_')[1])) in
                    {(x,y) for x in range(2,6) for y in (2,3)} | {(2,4),(3,4),(4,4)}}
    colors = ['limegreen' if n in stand_nodes else 'gold' if n in centre_nodes else 'lightblue' for n in G]
    road_colors = {'local': 'grey', 'main': 'darkblue', 'city_centre': 'red', 'main_centre': 'violet'}
    fig, ax = plt.subplots(figsize=(12, 11))
    for node, col in zip(G, colors):
        x, y = positions[node]
        ax.scatter([x], [y], s=300, color=col, edgecolor='black', linewidth=.4, zorder=3)
        ax.text(x, y, node, ha='center', va='center', fontsize=6, zorder=4)
    for (u, v) in edges:
        x0, y0 = positions[u]
        x1, y1 = positions[v]
        color = road_colors[graph.road_data[(u, v)]['road_type']]
        
        dx, dy = x1 - x0, y1 - y0
        side = 0.08 if (v, u) in graph.road_data else 0.0
        ax.annotate('', xy=(x1 - .16*dx + side*dy, y1 - .16*dy - side*dx),
                    xytext=(x0 + .16*dx + side*dy, y0 + .16*dy - side*dx),
                    arrowprops=dict(arrowstyle='->', color=color, lw=1.2))
    legend = [Line2D([0],[0], marker='o', color='w', markerfacecolor=c, markeredgecolor='black', label=label, markersize=9)
              for c,label in [('lightblue','Regular intersection'),('gold','City centre'),('limegreen','Taxi parking')]]
    legend += [Line2D([0],[0],color=color,label=kind.replace('_',' ').title(),linewidth=2) for kind,color in road_colors.items()]
    ax.legend(handles=legend, loc='upper left', bbox_to_anchor=(1,1))
    ax.set_title('Taxi City — 8 × 8 Grid')
    ax.set_aspect('equal')
    ax.axis('off')
    fig.tight_layout()
    out=Path(output);out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out,dpi=170,bbox_inches='tight')
    if show: plt.show()
    plt.close(fig)
    return out

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output', default='results/city_network.png')
    parser.add_argument('--show', action='store_true')
    args=parser.parse_args()
    print(plot_network(args.output,args.show))
