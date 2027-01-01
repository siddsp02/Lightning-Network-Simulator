import random
from itertools import product

from src.graph import Graph
from src.simulator import Simulator


def main() -> None:
    graph = Graph[str]()
    graph.add_nodes_from(map("".join, product("abcd", repeat=3)))
    Simulator(graph).run()


if __name__ == "__main__":
    # To be modified later. Having a seed allows reproducible results.
    random.seed(10)

    import cProfile
    import pstats

    with cProfile.Profile() as pr:
        main()
        pr.print_stats(pstats.SortKey.TIME)
