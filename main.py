# !usr/bin/env python3

import random
import statistics
import time
from collections import Counter, deque
from functools import partial
from itertools import batched, combinations, filterfalse, pairwise, product
from pprint import pprint
from typing import Iterable

from src.graph import Graph
from src.utils import TxData, TxStatus

NUMBER_OF_TRANSACTIONS = 100_000
CHANNELS_PER_NODE = 4
MIN_TRANSACTION_VALUE = 5
MAX_TRANSACTION_VALUE = 250
DEFAULT_TRANSACTION_VALUE = MIN_TRANSACTION_VALUE
DEFAULT_CHANNEL_BALANCE = MAX_TRANSACTION_VALUE


def remaining_nodes(graph: Graph, node: str) -> list[str]:
    return list(graph.nodes - graph[node].keys() - {node})


def max_channels_created(graph: Graph, node: str) -> bool:
    return len(graph[node]) == CHANNELS_PER_NODE


def unpopulated_nodes(graph: Graph, nodes: Iterable[str]) -> Iterable[str]:
    return (node for node in nodes if not max_channels_created(graph, node))


def _open_channel(graph: Graph[str], u: str, v: str) -> None:
    if graph.has_edge(u, v):
        raise Exception("Channel/edge already exists.")
    graph.open_bichannels(
        [((u, DEFAULT_CHANNEL_BALANCE), (v, DEFAULT_CHANNEL_BALANCE))]
    )


# The following code is supposed to generate channels on a graph
# with at least N nodes per channel, but it is still a WIP.
# There needs to be a more efficient way to generate channels,
# which will be added later on.


def generate_channels(graph: Graph) -> None:
    nodes = unpopulated_nodes(graph, sorted(graph.nodes))
    for node in nodes:
        neighbours = unpopulated_nodes(graph, remaining_nodes(graph, node))
        for neighbour in neighbours:
            _open_channel(graph, node, neighbour)
            if max_channels_created(graph, node):
                break


def generate_channels_hub_and_spoke(graph: Graph, n: int = 1) -> None:
    peers = sorted(graph.nodes)
    random.shuffle(peers)
    hubs, nodes = peers[:n], peers[n:]
    groups = batched(nodes, (len(nodes) + 1) // n)
    for hub, group in zip(hubs, groups, strict=True):
        for node in group:
            _open_channel(graph, hub, node)
    # Make sure all lightning hubs are connected to each other.
    for u, v in combinations(hubs, 2):
        _open_channel(graph, u, v)


def _send(graph: Graph[str], sender: str, receiver: str, amount: int) -> TxData[str]:
    paths = graph.shortest_path(sender)
    if receiver not in paths:
        return TxData(deque(), sender, receiver, 0, 0, TxStatus.UNREACHABLE)
    path = deque(paths[receiver])
    hops = len(path) - 1
    if any(max(graph[u][v]["channels"].values()) < amount for u, v in pairwise(path)):
        return TxData(path, sender, receiver, 0, hops, TxStatus.INSUFFICIENT_FUNDS)
    for edge in pairwise(path):
        graph.transfer(edge, amount)
    return TxData(path, sender, receiver, amount, hops, TxStatus.SUCCESS)


def generate_txs(
    graph: Graph,
    n: int = NUMBER_OF_TRANSACTIONS,
    txval: int = DEFAULT_TRANSACTION_VALUE,
) -> list[TxData[str]]:
    txs: list[TxData[str]] = []
    nodes = sorted(graph.nodes)
    while len(txs) < n:
        sender, receiver = random.sample(nodes, 2)
        balance = sum(sum(data["channels"].values()) for data in graph[sender].values())
        if balance < txval:
            continue
        txs.append(_send(graph, sender, receiver, txval))
    return txs


def print_statistics(txs: list[TxData[str]], elapsed: float) -> None:
    counter = Counter(tx.status for tx in txs)
    successes = counter[TxStatus.SUCCESS]
    attempts = len(txs)
    failures = attempts - successes
    successful_hops = [tx.hops for tx in txs if tx.status == TxStatus.SUCCESS]
    avg_hops = statistics.mean(successful_hops)
    med_hops = statistics.median(successful_hops)
    max_hops_tx = max(
        (tx for tx in txs if tx.status != TxStatus.UNREACHABLE), key=lambda x: x.hops
    )

    pprint(counter)
    print()
    print(
        "=" * 80,
        f"Attempted Transactions: {attempts:_}",
        f"Successes: {successes}",
        f"Failures: {failures}",
        f"Success Rate: {successes/attempts:.2%}",
        f"Attempted Transactions Per Second: {attempts // elapsed}",
        f"Average Hops Per Successful Transaction: {avg_hops:.1f}",
        f"Median Hops Per Successful Transaction: {med_hops:.1f}",
        "=" * 80,
        sep="\n",
    )
    print(f"Max Hops For Transaction: {max_hops_tx.hops}")
    print(max_hops_tx)


def main() -> None:
    # Make a graph with m**n nodes
    graph = Graph[str]()
    graph.add_nodes_from(map("".join, product("abcd", repeat=3)))

    # Populate graph with channels
    print("Generating channels...")
    generate_channels(graph)
    print("Finished generating channels.")

    # Generate transactions on the network.
    print("Generating transactions...")
    start = time.perf_counter()
    txs = generate_txs(graph)
    elapsed = time.perf_counter() - start
    print("Finished generating transactions.\n")

    print_statistics(txs, elapsed)
    if len(graph) <= 30:
        print("=" * 80)
        pprint(graph)
        print("=" * 80)


if __name__ == "__main__":
    # To be modified later. Having a seed allows reproducible results.
    random.seed(10)

    import cProfile
    import pstats

    # main()
    with cProfile.Profile() as pr:
        main()
        pr.print_stats(pstats.SortKey.TIME)
