"""
Dynamic Risk Engine
===================
Extends the static RiskMap with real-time risk updates.
Supports adding/removing obstacles dynamically and recalculating
edge weights without rebuilding the full graph.
"""

import math
import logging
from typing import List, Optional, Tuple, Dict, Any
import networkx as nx
from shapely.geometry import Point, LineString, Polygon
import geopandas as gpd

logger = logging.getLogger(__name__)


class DynamicRiskEngine:
    """
    Manages real-time risk updates on a NetworkX graph.

    Usage
    -----
    engine = DynamicRiskEngine(G)
    engine.add_obstacle(lat=51.5, lon=-0.12, radius_m=200, risk_multiplier=5.0)
    engine.recalculate_affected_edges()
    """

    # Road-type base risk multipliers
    HIGHWAY_RISK: Dict[str, float] = {
        "motorway": 2.5,
        "trunk": 2.2,
        "primary": 2.0,
        "secondary": 1.5,
        "tertiary": 1.3,
        "residential": 1.2,
        "living_street": 1.1,
        "unclassified": 1.0,
    }

    def __init__(
        self,
        graph: nx.MultiDiGraph,
        cost_per_unit_dist: float = 1.0,
        risk_weight: float = 10.0,
    ):
        self.graph = graph
        self.cost_per_unit_dist = cost_per_unit_dist
        self.risk_weight = risk_weight

        # Dynamic obstacles: list of shapely geometries with risk multipliers
        self._obstacles: List[Tuple[Any, float]] = []  # (geometry, multiplier)

        # Cache of base weights before dynamic risk (populated on first call)
        self._base_weights: Dict[Tuple, float] = {}
        self._initialise_base_weights()
        
        # Telemetry state cache for global scaling
        self.battery_remaining_pct = 100
        self.flight_mode = "UNKNOWN"

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    def _initialise_base_weights(self):
        """Compute and cache base edge weights from road attributes."""
        for u, v, key, data in self.graph.edges(keys=True, data=True):
            length = data.get("length", 1.0)
            highway = data.get("highway", "unclassified")
            if isinstance(highway, list):
                highway = highway[0]

            pop_risk = self.HIGHWAY_RISK.get(highway, 1.0)
            base_cost = self._edge_cost(length, pop_risk)
            self._base_weights[(u, v, key)] = base_cost
            data["weight"] = base_cost
            data["risk_score"] = pop_risk

        logger.info(
            f"[DynamicRiskEngine] Initialised {len(self._base_weights)} edge base weights."
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_obstacle(
        self,
        lat: float,
        lon: float,
        radius_m: float = 100.0,
        risk_multiplier: float = 10.0,
    ) -> int:
        """
        Add a circular no-fly zone obstacle.

        Parameters
        ----------
        lat, lon        : Centre of the obstacle (WGS-84).
        radius_m        : Radius in metres (approximated in degrees).
        risk_multiplier : How much to multiply edge risk within the zone.

        Returns
        -------
        Index of the new obstacle (for later removal).
        """
        # Approximate degrees from metres (1 deg lat ≈ 111 139 m)
        radius_deg = radius_m / 111_139.0
        circle = Point(lon, lat).buffer(radius_deg)
        self._obstacles.append((circle, risk_multiplier))
        idx = len(self._obstacles) - 1
        logger.info(
            f"[DynamicRiskEngine] Added obstacle #{idx} at ({lat},{lon}) "
            f"r={radius_m}m mult={risk_multiplier}"
        )
        return idx

    def remove_obstacle(self, index: int):
        """Remove a previously added obstacle by index."""
        if 0 <= index < len(self._obstacles):
            self._obstacles[index] = (None, 1.0)  # Nullify without shifting indices
            logger.info(f"[DynamicRiskEngine] Removed obstacle #{index}")

    def recalculate_affected_edges(self) -> int:
        """
        Recompute weights for all edges affected by current dynamic obstacles.
        Returns the number of edges updated.
        """
        updated = 0
        active_obstacles = [(g, m) for g, m in self._obstacles if g is not None]

        for u, v, key, data in self.graph.edges(keys=True, data=True):
            base_cost = self._base_weights.get((u, v, key), data.get("weight", 1.0))
            dynamic_multiplier = 1.0

            if active_obstacles:
                edge_geom = self._edge_geometry(u, v, data)
                for geom, mult in active_obstacles:
                    if edge_geom.intersects(geom):
                        dynamic_multiplier = max(dynamic_multiplier, mult)

            # Apply global telemetry risk multipliers
            global_multiplier = 1.0
            if self.battery_remaining_pct < 20: 
                global_multiplier *= 2.0  # Double risk if low battery
            elif self.battery_remaining_pct < 40:
                global_multiplier *= 1.5
                
            if self.flight_mode == "RTL":
                global_multiplier *= 0.5  # RTL paths are 'safer' / preferred if already engaged

            new_weight = base_cost * dynamic_multiplier * global_multiplier
            if data.get("weight") != new_weight:
                data["weight"] = new_weight
                data["dynamic_risk_multiplier"] = dynamic_multiplier
                data["global_telemetry_multiplier"] = global_multiplier
                updated += 1

        logger.info(
            f"[DynamicRiskEngine] Recalculated {updated} edges "
            f"({len(active_obstacles)} active obstacles)."
        )
        return updated

    def get_risk_at(self, lat: float, lon: float) -> float:
        """
        Return the combined risk multiplier at a given coordinate.
        Useful for visualisation or sensor fusion.
        """
        pt = Point(lon, lat)
        total = 1.0
        for geom, mult in self._obstacles:
            if geom is not None and pt.within(geom):
                total = max(total, mult)
        return total

    def snapshot(self) -> Dict[str, Any]:
        """Return a JSON-serialisable snapshot of current risk state."""
        return {
            "num_edges": self.graph.number_of_edges(),
            "num_active_obstacles": sum(1 for g, _ in self._obstacles if g is not None),
            "risk_weight": self.risk_weight,
            "battery_remaining": self.battery_remaining_pct,
            "flight_mode": self.flight_mode
        }
        
    def update_from_telemetry(self, telemetry_state: Any) -> int:
        """
        Updates internal global risk state depending on live telemetry (e.g battery).
        """
        changed = False
        if telemetry_state.battery_remaining != self.battery_remaining_pct:
            self.battery_remaining_pct = telemetry_state.battery_remaining
            changed = True
            
        if telemetry_state.flight_mode != self.flight_mode:
            self.flight_mode = telemetry_state.flight_mode
            changed = True
            
        if changed:
            logger.info(f"[DynamicRiskEngine] Telemetry update triggered risk recalc (Bat: {self.battery_remaining_pct}%, Mode: {self.flight_mode})")
            return self.recalculate_affected_edges()
        return 0

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _edge_cost(self, length: float, risk_score: float) -> float:
        traversal = length * self.cost_per_unit_dist
        excess = max(0.0, risk_score - 1.0)
        penalty = length * excess * self.risk_weight
        return traversal + penalty

    def _edge_geometry(self, u, v, data) -> LineString:
        if "geometry" in data:
            return data["geometry"]
        u_node = self.graph.nodes[u]
        v_node = self.graph.nodes[v]
        return LineString(
            [(u_node["x"], u_node["y"]), (v_node["x"], v_node["y"])]
        )
