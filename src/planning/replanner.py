"""
Real-Time Re-Planner
====================
Monitors the dynamic risk engine for changes and triggers re-planning
when the current path is no longer safe or optimal.
"""

import time
import logging
import threading
from typing import List, Optional, Tuple, Callable

import networkx as nx

from src.planning.algorithms import PathPlanner
from src.risk_engine.dynamic_risk import DynamicRiskEngine

logger = logging.getLogger(__name__)


class RealTimeRePlanner:
    """
    Continuously monitors the graph for risk changes and re-plans the route
    when the current path is invalidated.

    Parameters
    ----------
    graph           : The NetworkX graph (shared reference, mutated in-place by DynamicRiskEngine).
    risk_engine     : DynamicRiskEngine instance managing the graph weights.
    start_node      : Starting node ID.
    end_node        : Destination node ID.
    poll_interval_s : How often (seconds) to check for risk changes.
    on_replan       : Optional callback invoked with (new_path, new_cost) on each re-plan.
    """

    def __init__(
        self,
        graph: nx.MultiDiGraph,
        risk_engine: DynamicRiskEngine,
        start_node,
        end_node,
        poll_interval_s: float = 5.0,
        on_replan: Optional[Callable] = None,
    ):
        self.graph = graph
        self.risk_engine = risk_engine
        self.start_node = start_node
        self.end_node = end_node
        self.poll_interval = poll_interval_s
        self.on_replan = on_replan

        self._planner = PathPlanner(graph)
        self._current_path: Optional[List] = None
        self._current_cost: float = float("inf")
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self):
        """Start the background re-planning loop."""
        if self._running:
            logger.warning("[RePlanner] Already running.")
            return
        self._running = True
        # Initial plan
        self._do_replan()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("[RePlanner] Started background re-planning loop.")

    def stop(self):
        """Stop the background loop."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=self.poll_interval + 1)
        logger.info("[RePlanner] Stopped.")

    @property
    def current_path(self) -> Optional[List]:
        with self._lock:
            return list(self._current_path) if self._current_path else None

    @property
    def current_cost(self) -> float:
        with self._lock:
            return self._current_cost

    def add_obstacle_and_replan(
        self,
        lat: float,
        lon: float,
        radius_m: float = 100.0,
        risk_multiplier: float = 10.0,
    ) -> int:
        """
        Convenience method: add an obstacle, recalculate edges, and immediately re-plan.
        Returns the obstacle index.
        """
        idx = self.risk_engine.add_obstacle(lat, lon, radius_m, risk_multiplier)
        self.risk_engine.recalculate_affected_edges()
        self._do_replan()
        return idx

    def remove_obstacle_and_replan(self, index: int):
        """Remove an obstacle and re-plan."""
        self.risk_engine.remove_obstacle(index)
        self.risk_engine.recalculate_affected_edges()
        self._do_replan()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _loop(self):
        while self._running:
            time.sleep(self.poll_interval)
            if not self._running:
                break
            updated = self.risk_engine.recalculate_affected_edges()
            if updated > 0:
                logger.info(f"[RePlanner] {updated} edges changed — triggering re-plan.")
                self._do_replan()

    def _do_replan(self):
        """Run A* and update current path if a better or valid route is found."""
        try:
            path, cost = self._planner.a_star(self.start_node, self.end_node)
        except Exception as e:
            logger.error(f"[RePlanner] Planning error: {e}")
            return

        if path is None:
            logger.warning("[RePlanner] No path found.")
            return

        with self._lock:
            old_cost = self._current_cost
            self._current_path = path
            self._current_cost = cost

        if abs(cost - old_cost) > 1e-3:
            logger.info(
                f"[RePlanner] New path: {len(path)} nodes, cost={cost:.2f} "
                f"(was {old_cost:.2f})"
            )
            if self.on_replan:
                try:
                    self.on_replan(path, cost)
                except Exception as e:
                    logger.error(f"[RePlanner] on_replan callback error: {e}")
