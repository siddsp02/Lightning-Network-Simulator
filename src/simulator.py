import random
import statistics
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from functools import cached_property
from itertools import combinations, pairwise
from networkx import NetworkXNoPath
from pprint import pprint
from typing import Iterable, NamedTuple

from more_itertools import divide

try:
    from src.graph import Graph
    from src.utils import TxData, TxStatus
except ImportError:
    from graph import Graph
    from utils import TxData, TxStatus


class SimulatorConfig(NamedTuple):
    number_of_txs: int = 100_000
    channels_per_node: int = 4
    tx_val: int = 5
    channel_balance: int = 250
    hubs: int = 0
    seed: int | None = None


@dataclass(frozen=True)
class SimulatorStats[K]:
    "Derive statistics from a snapshot of recorded transactions."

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
        neighbours = self.graph[node]
        return [peer for peer in self.graph if peer != node and peer not in neighbours]

    def max_channels_created(self, node: K) -> bool:
        return len(self.graph[node]) == self.config.channels_per_node

    def unpopulated_nodes(self, nodes: Iterable[K]) -> Iterable[K]:
        return (node for node in nodes if not self.max_channels_created(node))

    def open_channel(self, u: K, v: K) -> None:
        if self.graph.has_edge(u, v):
            raise Exception("Channel/edge already exists.")
        balance = self.config.channel_balance
        self.graph.open_bichannels([((u, balance), (v, balance))])

    def generate_channels(self) -> None:
        "Greedily connect peers up to the per-node channel limit."
        nodes = self.unpopulated_nodes(self.graph)
        for node in nodes:
            remaining_nodes = self.remaining_nodes(node)
            random.shuffle(remaining_nodes)
            neighbours = self.unpopulated_nodes(remaining_nodes)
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
        if sender == receiver:
            raise ValueError("Sender and receiver must be different.")

        try:
            path = self.graph.shortest_path(sender, receiver)
        except NetworkXNoPath:
            return TxData([], sender, receiver, 0, 0, TxStatus.UNREACHABLE)

        hops = len(path) - 1

        if amount > self.graph.max_sendable_along_path(path):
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
