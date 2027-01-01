from collections import deque
from unittest.mock import patch

import pytest

from src.graph import Graph
from src.simulator import Simulator, SimulatorConfig, SimulatorStats
from src.utils import TxData, TxStatus


@pytest.fixture
def sim() -> Simulator[str]:
    graph = Graph[str]()
    graph.add_nodes_from("abcde")
    return Simulator(graph, SimulatorConfig(channel_balance=10))


def test_open_channel(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")

    assert sim.graph["a"]["b"]["channels"] == {0: 10}
    assert sim.graph["b"]["a"]["channels"] == {0: 10}
    assert set(sim.remaining_nodes("a")) == set("cde")


@pytest.mark.parametrize("u, v", [("a", "a"), ("a", "z"), ("z", "a")])
def test_invalid_channel(sim: Simulator[str], u: str, v: str) -> None:
    with pytest.raises(ValueError):
        sim.open_channel(u, v)
    assert sim.graph.number_of_edges() == 0


def test_duplicate_channel(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")
    with pytest.raises(Exception, match="already exists"):
        sim.open_channel("b", "a")
    assert sim.graph["a"]["b"]["channels"] == {0: 10}


def test_channel_limit(sim: Simulator[str]) -> None:
    for peer in "bcde":
        sim.open_channel("a", peer)

    assert sim.max_channels_created("a")
    assert not sim.max_channels_created("b")
    assert set(sim.unpopulated_nodes(sim.graph)) == set("bcde")


def test_generate_channels(sim: Simulator[str]) -> None:
    sim.generate_channels()

    for node in sim.graph:
        assert set(sim.graph[node]) == set("abcde") - {node}
        assert sim.remaining_nodes(node) == []


@pytest.mark.parametrize("n", [1, 2])
def test_hub_and_spoke(sim: Simulator[str], n: int) -> None:
    with patch("src.simulator.random.shuffle"):
        sim.generate_channels_hub_and_spoke(n)

    hubs = set("abcde"[:n])
    for hub in hubs:
        assert hubs - {hub} <= set(sim.graph[hub])
    for spoke in set(sim.graph) - hubs:
        assert len(sim.graph[spoke]) == 1
        assert set(sim.graph[spoke]) <= hubs
    assert sorted(len(sim.graph[h]) for h in hubs) == ([4] if n == 1 else [2, 3])


def test_send_multiple_hops(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")
    sim.open_channel("b", "c")

    tx = sim.send("a", "c", 10)

    assert tx == TxData(deque("abc"), "a", "c", 10, 2, TxStatus.SUCCESS)
    for u, v in [("a", "b"), ("b", "c")]:
        assert sim.graph[u][v]["channels"] == {0: 0}
        assert sim.graph[v][u]["channels"] == {0: 20}


def test_insufficient_funds_on_last_hop(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")
    sim.graph.open_channels([("b", "c", 2)])

    tx = sim.send("a", "c", 3)

    assert tx == TxData(deque("abc"), "a", "c", 0, 2, TxStatus.INSUFFICIENT_FUNDS)
    assert sim.graph["a"]["b"]["channels"] == {0: 10}
    assert sim.graph["b"]["a"]["channels"] == {0: 10}
    assert sim.graph["b"]["c"]["channels"] == {0: 2}
    assert sim.graph["c"]["b"]["channels"] == {0: 0}


def test_unreachable(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")
    tx = sim.send("a", "c", 1)
    assert tx == TxData(deque(), "a", "c", 0, 0, TxStatus.UNREACHABLE)
    assert sim.graph["a"]["b"]["channels"] == {0: 10}


def test_generate_txs_skips_unfunded_senders(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")
    sim.config = sim.config._replace(number_of_txs=2, tx_val=3)
    pairs = [("c", "a"), ("a", "b"), ("b", "c")]
    with patch("src.simulator.random.sample", side_effect=pairs):
        with patch("src.simulator.time.perf_counter", side_effect=[1.0, 1.5]):
            txs = sim.generate_txs()
    assert sim.stats.transactions_per_second == 4.0

    assert (
        txs
        == sim.txs
        == [
            TxData(deque("ab"), "a", "b", 3, 1, TxStatus.SUCCESS),
            TxData(deque(), "b", "c", 0, 0, TxStatus.UNREACHABLE),
        ]
    )


def test_integer_nodes() -> None:
    graph = Graph[int]()
    graph.add_nodes_from([0, 1])
    sim = Simulator(graph, SimulatorConfig())
    sim.open_channel(0, 1)
    assert sim.send(0, 1, 5) == TxData(deque([0, 1]), 0, 1, 5, 1, TxStatus.SUCCESS)


def test_print_statistics(
    sim: Simulator[str], capsys: pytest.CaptureFixture[str]
) -> None:
    sim.txs = [
        TxData(deque("ab"), "a", "b", 5, 1, TxStatus.SUCCESS),
        TxData(deque("abc"), "a", "c", 5, 2, TxStatus.SUCCESS),
        TxData(deque("ab"), "a", "b", 0, 1, TxStatus.INSUFFICIENT_FUNDS),
        TxData(deque(), "a", "d", 0, 0, TxStatus.UNREACHABLE),
    ]
    sim.elapsed = 2.0
    sim.print_stats()

    output = capsys.readouterr().out
    assert "Attempted Transactions: 4" in output
    assert "Successes: 2" in output
    assert "Failures: 2" in output
    assert "Success Rate: 50.00%" in output
    assert "Attempted Transactions Per Second: 2" in output
    assert "Average Hops Per Successful Transaction: 1.5" in output
    assert "Median Hops Per Successful Transaction: 1.5" in output
    assert "Max Hops For Transaction: 2" in output


def test_stats_empty_and_unreachable(sim: Simulator[str]) -> None:
    empty = sim.stats
    assert empty.attempts == 0
    assert empty.success_rate == empty.transactions_per_second == 0
    assert empty.max_hops_tx is None

    sim.txs.append(sim.send("a", "b", 1))
    stats = sim.stats
    assert stats.failures == stats.attempts == 1
    assert stats.successes == 0
    assert stats.average_hops == stats.median_hops == 0
    assert stats.max_hops_tx is None
    assert empty.attempts == 0
    sim.print_stats()


def test_stats_mixed_results(sim: Simulator[str]) -> None:
    sim.open_channel("a", "b")
    sim.open_channel("b", "c")
    sim.txs = [sim.send("a", "b", 1), sim.send("a", "c", 10)]
    sim.elapsed = 4.0

    stats = sim.stats
    assert stats.status_counts == {TxStatus.SUCCESS: 1, TxStatus.INSUFFICIENT_FUNDS: 1}
    assert stats.success_rate == 0.5
    assert stats.transactions_per_second == 0.5
    assert stats.average_hops == stats.median_hops == 1
    assert stats.max_hops_tx == sim.txs[1]


def test_stats_from_transactions() -> None:
    direct = TxData(deque("ab"), "a", "b", 1, 1, TxStatus.SUCCESS)
    routed = TxData(deque("abcd"), "a", "d", 1, 3, TxStatus.SUCCESS)
    failed = TxData(deque("abcde"), "a", "e", 0, 4, TxStatus.INSUFFICIENT_FUNDS)
    stats = SimulatorStats((direct, routed, failed), elapsed=2.0)

    assert stats.attempts == 3
    assert stats.successes == 2
    assert stats.failures == 1
    assert stats.success_rate == pytest.approx(2 / 3)
    assert stats.transactions_per_second == 1.5
    assert stats.average_hops == stats.median_hops == 2
    assert stats.max_hops_tx == failed
