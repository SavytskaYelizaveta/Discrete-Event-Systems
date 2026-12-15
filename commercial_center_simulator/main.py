import argparse

import RVgenerator


def main():
    parser = argparse.ArgumentParser(
        description="Generate uniform numbers with an LCG, generate Log-Normal, "
                    "Compound Poisson and Beta(2,2) random variables from them, "
                    "and run the chi-square, serial and autocorrelation tests."
    )
    parser.add_argument("--n", type=int, default=10000,
                        help="number of uniform numbers to generate (default: 10000)")
    parser.add_argument("--seed", type=int, default=1,
                        help="LCG seed (default: 1)")
    parser.add_argument("--mu", type=float, default=0,
                        help="Log-Normal mu (default: 0)")
    parser.add_argument("--sigma", type=float, default=1,
                        help="Log-Normal sigma (default: 1)")
    parser.add_argument("--lam", type=float, default=3,
                        help="Compound Poisson rate lambda (default: 3)")
    parser.add_argument("--mean-jump", type=float, default=1,
                        help="Compound Poisson mean jump size (default: 1)")
    parser.add_argument("--alpha", type=float, default=0.05,
                        help="significance level of the tests (default: 0.05)")
    parser.add_argument("--plot", action="store_true",
                        help="show the histograms with the theoretical densities")
    parser.add_argument("--save-plot", metavar="FILE",
                        help="save the histograms to FILE (e.g. plots.png) instead of showing them")
    args = parser.parse_args()

    if args.n < 100:
        parser.error("--n must be at least 100")
    if args.seed <= 0:
        parser.error("--seed must be a positive integer")
    if args.sigma <= 0 or args.lam <= 0 or args.mean_jump <= 0:
        parser.error("--sigma, --lam and --mean-jump must be positive")
    if not 0 < args.alpha < 1:
        parser.error("--alpha must be between 0 and 1")

    RVgenerator.run(
        N=args.n,
        seed=args.seed,
        mu=args.mu,
        sigma=args.sigma,
        lam=args.lam,
        mean_jump=args.mean_jump,
        alpha=args.alpha,
        plot=args.plot,
        save_path=args.save_plot,
    )


if __name__ == "__main__":
    main()
