import cProfile
import pstats
import random
from itertools import product

from src.graph import Graph
from src.simulator import Simulator, SimulatorConfig


def main() -> None:
    graph = Graph[str]()
    graph.add_nodes_from(map("".join, product("abcd", repeat=3)))
    config = SimulatorConfig()
    Simulator(graph, config).run()


if __name__ == "__main__":
    # To be modified later. Having a seed allows reproducible results.
    random.seed(10)

    with cProfile.Profile() as pr:
        main()

    pr.dump_stats("simulator.prof")
    pr.print_stats(pstats.SortKey.TIME)
