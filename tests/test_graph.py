from itertools import combinations

import pytest

from src.graph import Graph

NODES = "abcdefgh"
VALID_GRAPH_EDGES = list(combinations(NODES, 2))
CHANNEL_BALANCE = 250


@pytest.fixture
def graph() -> Graph[str]:
    graph = Graph[str]()
    graph.add_nodes_from(NODES)
    return graph


@pytest.mark.parametrize("a, b", VALID_GRAPH_EDGES)
def test_open_channel_valid_edges(graph: Graph[str], a: str, b: str) -> None:
    graph.open_bichannels([((a, CHANNEL_BALANCE), (b, CHANNEL_BALANCE))])
    assert graph[a][b]["channels"] == {0: CHANNEL_BALANCE}
    assert graph[b][a]["channels"] == {0: CHANNEL_BALANCE}


@pytest.mark.parametrize("x, y", [(-3, -3), (-3, 3), (3, -3)])
def test_open_channel_negative_balance(graph: Graph[str], x: int, y: int) -> None:
    with pytest.raises(ValueError):
        graph.open_bichannels([(("a", x), ("c", y))])
    assert graph.number_of_edges() == 0


@pytest.mark.parametrize("a, b", [("a", "z"), ("z", "a")])
def test_open_channel_rejects_missing_nodes(graph: Graph[str], a: str, b: str) -> None:
    with pytest.raises(ValueError):
        graph.open_channels([((a, b), 3)])

    assert "z" not in graph


def test_open_channel_to_self(graph: Graph[str]) -> None:
    with pytest.raises(ValueError):
        graph.open_channels([(("a", "a"), 3)])
    assert not graph.has_edge("a", "a")


def test_open_multiple_channels(graph: Graph[str]) -> None:
    graph.open_channels([(("a", "b"), 3), (("a", "b"), 5)])

    assert graph["a"]["b"]["channels"] == {0: 3, 1: 5}
    assert graph["b"]["a"]["channels"] == {0: 0, 1: 0}

    graph.close_channel(("a", "b"), 0)

    assert graph["a"]["b"]["channels"] == {1: 5}
    assert graph["b"]["a"]["channels"] == {1: 0}


def test_close_channel_never_opened(graph: Graph[str]) -> None:
    with pytest.raises(KeyError):
        graph.close_channel(("a", "b"), 0)


@pytest.mark.parametrize("a, b", [("a", "z"), ("z", "a"), ("q", "r"), ("r", "q")])
def test_close_channel_invalid_nodes(graph: Graph[str], a: str, b: str) -> None:
    with pytest.raises(KeyError):
        graph.close_channel((a, b), 0)


@pytest.mark.parametrize("a, b", VALID_GRAPH_EDGES)
def test_close_opened_channel(graph: Graph[str], a: str, b: str) -> None:
    graph.open_bichannels([((a, CHANNEL_BALANCE), (b, CHANNEL_BALANCE))])
    graph.close_channel((a, b), 0)

    assert graph[a][b]["channels"] == {}
    assert graph[b][a]["channels"] == {}


def test_transfer(graph: Graph[str]) -> None:
    graph.open_bichannels([(("a", CHANNEL_BALANCE), ("b", CHANNEL_BALANCE))])
    amount = CHANNEL_BALANCE // 2
    graph.transfer(("a", "b"), amount)

    assert graph["a"]["b"]["channels"] == {0: CHANNEL_BALANCE - amount}
    assert graph["b"]["a"]["channels"] == {0: CHANNEL_BALANCE + amount}


def test_send(graph: Graph[str]) -> None:
    graph.open_bichannels([(("a", 1), ("b", 1))])

    with pytest.raises(ValueError):
        graph.send("a", "b", 2)

    assert graph["a"]["b"]["channels"] == {0: 1}
    assert graph["b"]["a"]["channels"] == {0: 1}

    graph.send("a", "b", 1)
    assert graph["a"]["b"]["channels"] == {0: 0}
    assert graph["b"]["a"]["channels"] == {0: 2}

    with pytest.raises(ValueError):
        graph.send("a", "b", -3)


def test_send_multiple_hops(graph: Graph[str]) -> None:
    graph.open_channels([(("a", "b"), 5), (("b", "c"), 3)])

    assert graph.max_sendable("a", "c") == 3
    with pytest.raises(ValueError):
        graph.send("a", "c", 4)
    assert graph["a"]["b"]["channels"] == {0: 5}

    graph.send("a", "c", 2)

    assert graph["a"]["b"]["channels"] == {0: 3}
    assert graph["b"]["a"]["channels"] == {0: 2}
    assert graph["b"]["c"]["channels"] == {0: 1}
    assert graph["c"]["b"]["channels"] == {0: 2}
