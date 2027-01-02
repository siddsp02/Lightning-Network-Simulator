import textwrap
from itertools import pairwise, starmap
from math import inf
from pprint import pformat
from typing import Any, Callable, Iterable, Literal, Self

import networkx as nx

type Edge[T] = tuple[T, T]
type ChannelSelector[T] = Callable[[dict[T, int]], T]


# Might comment out.
def is_valid_amount(amount: int | float) -> bool:
    return isinstance(amount, int) and amount >= 0


def valid_amounts(amounts: list[int | float]) -> bool:
    return all(isinstance(amount, int) and amount >= 0 for amount in amounts)


def max_balance[T](dct: dict[T, int]) -> T:
    return max(dct, key=dct.__getitem__)


class Graph[K](nx.DiGraph):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._make_edges_symmetrical()

    def __repr__(self) -> str:
        data = pformat(dict(self.adjacency()))
        body = textwrap.indent(data, "    ")
        return f"{type(self).__name__}(\n{body},\n)"

    __str__ = __repr__
    shortest_path = nx.shortest_path

    def add_edge(self, u: K, v: K, **attr) -> None:  # type: ignore
        "Adds an edge to the graph, ensuring edges are mirrored properly."
        super().add_edge(u, v, channels={}, **attr)
        super().add_edge(v, u, channels={}, **attr)

    def _make_edges_symmetrical(self) -> None:
        for u, v in list(self.edges):
            self.add_edge(u, v)

    @classmethod
    def generate_random(cls, n: int, p: float, seed: int | None = None) -> Self:
        return nx.erdos_renyi_graph(n, p, seed, directed=True, create_using=cls)

    def add_with_next_key(self, edge: Edge[K], amount: int) -> None:
        u, v = edge
        key = max(self[u][v]["channels"], default=-1) + 1
        self[u][v]["channels"][key] = amount

    def open_bichannels(
        self, channels: Iterable[tuple[tuple[K, int], tuple[K, int]]]
    ) -> None:
        """Opens multiple channels initialized with balances on both sides.
        Calling two edges that connect the same nodes doesn't update the same
        channel, but opens a new one instead."""
        for (u, u_balance), (v, v_balance) in channels:
            if u not in self or v not in self:
                raise ValueError("Both nodes must exist before opening a channel.")
            if u == v:
                raise ValueError("A node cannot open a channel with itself.")
            if not valid_amounts([u_balance, v_balance]):
                raise ValueError("Invalid amounts.")
            if not self.has_edge(u, v):
                self.add_edge(u, v)
            self.add_with_next_key((u, v), u_balance)
            self.add_with_next_key((v, u), v_balance)

    def open_channels(self, channels: Iterable[tuple[Edge[K], int]]) -> None:
        """Opens multiple channels with balances only on one side. Note that calling
        two edges that have the same connecting nodes doesn't update the same channel,
        but opens a new one instead. If a channel (u, v, amount) is opened, and then
        another channel (v, u, amount) is opened, 2 channels will be created."""
        self.open_bichannels(((u, amount), (v, 0)) for (u, v), amount in channels)

    def close_channel(self, channel: Edge[K], id_: int) -> None:
        "Closes a channel and removes it from the graph. `id_` is the channel id."
        u, v = channel
        del self[u][v]["channels"][id_]
        del self[v][u]["channels"][id_]

    def edge_cost(self, edge: Edge[K]) -> float:
        return 1 if edge in self.edges else inf

    def transfer(
        self,
        edge: Edge[K],
        amount: int,
        selector: ChannelSelector[K] = max_balance,
    ) -> None:
        """Transfer an amount across an edge (u, v). A selector function
        can be supplied as an argument to choose which channel to transfer
        through. By default, the one with the greatest balance is chosen
        since it ensures the highest probability of a transfer occurring."""
        if edge not in self.edges:
            raise LookupError(f"Edge {edge} does not exist.")
        if not is_valid_amount(amount):
            raise ValueError("Amount transferred must be a non-negative integer.")
        u, v = edge
        u_channels = self[u][v]["channels"]
        channel_id = selector(u_channels)
        balance = u_channels[channel_id]
        if amount > balance:
            raise ValueError("Amount exceeds the selected channel's balance")
        v_channels = self[v][u]["channels"]
        u_channels[channel_id] -= amount
        v_channels[channel_id] += amount

    def _transfer_no_check(
        self,
        edge: Edge[K],
        amount: int,
        selector: ChannelSelector[K] = max_balance,
    ) -> None:
        u, v = edge
        u_channels = self[u][v]["channels"]
        v_channels = self[v][u]["channels"]
        channel_id = selector(u_channels)
        u_channels[channel_id] -= amount
        v_channels[channel_id] += amount

    def send(self, source: K, target: K, amount: int) -> None:
        if not is_valid_amount(amount) or amount > self.max_sendable(source, target):
            raise ValueError
        path = self.shortest_path(source, target)
        for edge in pairwise(path):
            self._transfer_no_check(edge, amount)

    def max_sendable_along_path(self, path: Iterable[K]) -> int:
        return min(
            max(self[u][v]["channels"].values(), default=0) for u, v in pairwise(path)
        )

    def max_sendable(self, source: K, target: K) -> int:
        path = self.shortest_path(source, target)
        return self.max_sendable_along_path(path)

    def _path_cost(self, path: Iterable[K]) -> float:
        return sum(starmap(self.edge_cost, pairwise(path)))


def main() -> None:
    g = Graph[int]()
    g.add_nodes_from(range(20))
    g.open_channels([((1, 0), 32), ((1, 3), 25), ((3, 1), 12)])
    print(g)
    # g.send(source=1, target=0, amount=20)
    # print(g)
    print(g.max_sendable(1, 3))


if __name__ == "__main__":
    main()
