"""
Stand-alone utilities: velocity cache, profile cache and transfer graph.
"""
from fraud_detection.feature_service import FeatureCache
from fraud_detection.feature_store import FeatureStore
from fraud_detection.services.graph_service import GraphIntelligenceService


def test_velocity_windows():
    cache, now = FeatureCache(), 1_000_000.0
    for seconds, amount, receiver in ((5, 500, "B"), (30, 1200, "C"), (1200, 8000, "D"), (90_000, 1, "E")):
        cache.record_transaction("A", receiver, amount, now - seconds)
    cache.record_transaction("A", "Z", 7, now + 50)  # the future must not count
    metrics = cache.get_velocity_metrics("A", "B", now)
    assert metrics["sender_transaction_count"] == 3 and metrics["sender_volume"] == 9700
    assert (metrics["velocity_10s_count"], metrics["velocity_1m_count"], metrics["velocity_1h_count"]) == (1, 2, 3)
    assert metrics["sender_seconds_since_last_tx"] == 5
    assert metrics["receiver_transaction_count"] == 1
    assert cache.get_velocity_metrics("nobody", "none", now)["sender_transaction_count"] == 0


def test_caches_are_bounded():
    cache = FeatureCache(max_keys=3, max_events_per_key=2)
    for i in range(10):
        cache.record_transaction(f"S{i}", "R", 1, i)
    assert len(cache._sent) == 3 and len(cache._received["R"]) == 2
    store = FeatureStore(max_entries=2)
    for i in range(5):
        store.put_account_profile(str(i), {"i": i})
    assert store.get_account_profile("0") is None and store.get_account_profile("4") == {"i": 4}
    assert FeatureStore(ttl_seconds=-1).get_account_profile("x") is None


def test_graph_finds_each_cycle_once_and_invents_nothing():
    graph = GraphIntelligenceService()
    for i, (a, b) in enumerate([("A", "B"), ("B", "C"), ("C", "A"), ("A", "B"), ("B", "A"), ("C", "D")]):
        graph.record_edge(a, b, 100.0, i)
    assert sorted(graph.detect_cycles()) == [["A", "B", "A"], ["A", "B", "C", "A"]]
    lonely = GraphIntelligenceService()
    lonely.record_edge("X", "Y", 50_000.0, 1)
    result = lonely.get_subgraph(["X", "Y"])
    assert result["nodes"] == ["X", "Y"] and len(result["edges"]) == 1 and result["cycles"] == []
