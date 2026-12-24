"""
Transfer graph: neighbourhoods and cycles over recorded transfers.

Not used by the scoring API. It reports only edges that were recorded; it never adds nodes, edges or risk scores
of its own.
"""
import threading
from typing import Any, Dict, List, Set, Tuple

Edge = Tuple[str, str, float, float]  # source, target, amount, time


class GraphIntelligenceService:
    """Thread-safe directed graph of transfers between accounts."""

    def __init__(self) -> None:
        self._edges: Dict[str, List[Edge]] = {}
        self._lock = threading.Lock()

    def record_edge(self, from_node: str, to_node: str, amount: float, timestamp: float) -> None:
        """Adds one transfer."""
        edge = (str(from_node), str(to_node), float(amount), float(timestamp))
        with self._lock:
            self._edges.setdefault(edge[0], []).append(edge)

    def detect_cycles(self, max_depth: int = 5) -> List[List[str]]:
        """Finds simple cycles of 2 to max_depth accounts, each once, as [A, B, C, A]."""
        neighbours = self._neighbours()
        cycles: List[List[str]] = []

        def extend(path: List[str]) -> None:
            for target in sorted(neighbours.get(path[-1], ())):
                if target == path[0] and len(path) >= 2:
                    cycles.append(path + [target])
                # Only visit accounts after the start, so every cycle is found from its smallest member only.
                elif target > path[0] and target not in path and len(path) < max_depth:
                    extend(path + [target])

        for start in sorted(neighbours):
            extend([start])
        return cycles

    def get_subgraph(self, accounts: List[str], hops: int = 2, max_depth: int = 5) -> Dict[str, Any]:
        """Accounts reachable within the given number of hops, the transfers between them, and their cycles."""
        neighbours = self._neighbours()
        nodes: Set[str] = {str(account) for account in accounts}
        frontier = set(nodes)
        for _ in range(hops):
            frontier = {t for source in frontier for t in neighbours.get(source, ())} - nodes
            nodes |= frontier

        with self._lock:
            edges = [e for source in nodes for e in self._edges.get(source, []) if e[1] in nodes]
        cycles = [cycle for cycle in self.detect_cycles(max_depth) if set(cycle) <= nodes]
        return {
            "nodes": sorted(nodes),
            "edges": [
                {"source": s, "target": t, "amount": a, "timestamp": moment}
                for s, t, a, moment in sorted(edges, key=lambda edge: edge[3])
            ],
            "cycles": cycles,
        }

    def _neighbours(self) -> Dict[str, Set[str]]:
        with self._lock:
            return {source: {edge[1] for edge in edges} for source, edges in self._edges.items()}
