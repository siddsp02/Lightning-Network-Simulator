import random
import statistics
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from functools import cached_property
from itertools import combinations, pairwise
import networkx as nx
from pprint import pprint
from typing import Iterable, NamedTuple

from more_itertools import divide

from src.graph import Graph

from src.utils import TxData, TxStatus

NUMBER_OF_TRANSACTIONS = 100_000
CHANNELS_PER_NODE = 4
MIN_TRANSACTION_VALUE = 5
MAX_TRANSACTION_VALUE = 250
DEFAULT_TRANSACTION_VALUE = MIN_TRANSACTION_VALUE
DEFAULT_CHANNEL_BALANCE = MAX_TRANSACTION_VALUE


class SimulatorConfig(NamedTuple):
    number_of_txs: int = 100_000
    channels_per_node: int = 4
    tx_val: int = 5
    channel_balance: int = 250
    hubs: int = 0
    seed: int | None = None


@dataclass(frozen=True)
class SimulatorStats[K]:
    """Derive statistics from a snapshot of recorded transactions."""

    txs: tuple[TxData[K], ...] = field(repr=False)
    elapsed: float

    @cached_property
    def _counts(self) -> Counter[TxStatus]:
        return Counter(tx.status for tx in self.txs)

    @property
    def status_counts(self) -> Counter[TxStatus]:
        return self._counts.copy()

    @property
    def attempts(self) -> int:
        return len(self.txs)

    @property
    def successes(self) -> int:
        return self._counts[TxStatus.SUCCESS]

    @property
    def failures(self) -> int:
        return self.attempts - self.successes

    @property
    def success_rate(self) -> float:
        return self.successes / self.attempts if self.attempts else 0.0

    @property
    def transactions_per_second(self) -> float:
        return self.attempts / self.elapsed if self.elapsed else 0.0

    @cached_property
    def _successful_hops(self) -> tuple[int, ...]:
        return tuple(tx.hops for tx in self.txs if tx.status == TxStatus.SUCCESS)

    @cached_property
    def average_hops(self) -> float:
        return statistics.mean(self._successful_hops) if self._successful_hops else 0.0

    @cached_property
    def median_hops(self) -> float:
        return (
            statistics.median(self._successful_hops) if self._successful_hops else 0.0
        )

    @cached_property
    def max_hops_tx(self) -> TxData[K] | None:
        return max(
            (tx for tx in self.txs if tx.status != TxStatus.UNREACHABLE),
            key=lambda tx: tx.hops,
            default=None,
        )


@dataclass(eq=False)
class Simulator[K]:
    """Generate channels and simulate transactions on the supplied graph."""

    graph: Graph[K]
    config: SimulatorConfig = SimulatorConfig()
    txs: list[TxData[K]] = field(default_factory=list, init=False, repr=False)
    elapsed: float = field(default=0.0, init=False)

    def remaining_nodes(self, node: K) -> list[K]:
        return list(self.graph.nodes - self.graph[node].keys() - {node})

    def max_channels_created(self, node: K) -> bool:
        return len(self.graph[node]) == CHANNELS_PER_NODE

    def unpopulated_nodes(self, nodes: Iterable[K]) -> Iterable[K]:
        return (node for node in nodes if not self.max_channels_created(node))

    def open_channel(self, u: K, v: K) -> None:
        if self.graph.has_edge(u, v):
            raise Exception("Channel/edge already exists.")
        balance = self.config.channel_balance
        self.graph.open_bichannels([((u, balance), (v, balance))])

    def generate_channels(self) -> None:
        """Greedily connect peers up to the per-node channel limit."""
        nodes = self.unpopulated_nodes(self.graph)
        for node in nodes:
            neighbours = self.unpopulated_nodes(self.remaining_nodes(node))
            for neighbour in neighbours:
                self.open_channel(node, neighbour)
                if self.max_channels_created(node):
                    break

    def generate_channels_hub_and_spoke(self, n: int = 1) -> None:
        peers = list(self.graph)
        random.shuffle(peers)
        hubs, nodes = peers[:n], peers[n:]

        for hub, group in zip(hubs, divide(n, nodes), strict=True):
            for node in group:
                self.open_channel(hub, node)

        # Make sure all lightning hubs are connected to each other.
        for u, v in combinations(hubs, 2):
            self.open_channel(u, v)

    def send(self, sender: K, receiver: K, amount: int) -> TxData[K]:
        paths = self.graph.shortest_path(sender)
        if receiver not in paths:
            return TxData([], sender, receiver, 0, 0, TxStatus.UNREACHABLE)
        path = paths[receiver]
        hops = len(path) - 1
        if any(
            max(self.graph[u][v]["channels"].values()) < amount
            for u, v in pairwise(path)
        ):
            return TxData(path, sender, receiver, 0, hops, TxStatus.INSUFFICIENT_FUNDS)
        for edge in pairwise(path):
            self.graph.transfer(edge, amount)
        return TxData(path, sender, receiver, amount, hops, TxStatus.SUCCESS)

    def generate_txs(self) -> list[TxData[K]]:
        start = time.perf_counter()
        nodes = list(self.graph)
        while len(self.txs) < self.config.number_of_txs:
            sender, receiver = random.sample(nodes, 2)
            balance = sum(
                sum(data["channels"].values()) for data in self.graph[sender].values()
            )
            if balance < self.config.tx_val:
                continue
            self.txs.append(self.send(sender, receiver, self.config.tx_val))
        self.elapsed += time.perf_counter() - start
        return self.txs

    @property
    def stats(self) -> SimulatorStats[K]:
        return SimulatorStats(tuple(self.txs), self.elapsed)

    def print_stats(self) -> None:
        stats = self.stats
        pprint(stats.status_counts)
        print()
        print(
            "=" * 80,
            f"Attempted Transactions: {stats.attempts:_}",
            f"Successes: {stats.successes}",
            f"Failures: {stats.failures}",
            f"Success Rate: {stats.success_rate:.2%}",
            f"Attempted Transactions Per Second: {stats.transactions_per_second:.2f}",
            f"Average Hops Per Successful Transaction: {stats.average_hops:.1f}",
            f"Median Hops Per Successful Transaction: {stats.median_hops:.1f}",
            "=" * 80,
            sep="\n",
        )
        if stats.max_hops_tx is not None:
            print(f"Max Hops For Transaction: {stats.max_hops_tx.hops}")
            print(stats.max_hops_tx)

    def run(self) -> None:
        # Populate graph with channels
        print("Generating channels...")
        self.generate_channels()
        print("Finished generating channels.")

        # Generate transactions on the network.
        print("Generating transactions...")
        self.generate_txs()
        print("Finished generating transactions.\n")

        self.print_stats()
        if len(self.graph) <= 30:
            print("=" * 80)
            pprint(self.graph)
            print("=" * 80)
