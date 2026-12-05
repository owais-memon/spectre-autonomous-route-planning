"""
Reproducible Benchmark Suite for Spectre Autonomous Route Planning & Multi-Agent System.

Measures:
1. Cached San Francisco OSMnx road graph loading, A* vs Dijkstra planning latency & path cost
2. Dynamic No-Fly Zone risk injection & real-time route replanning cost delta
3. Waypoint conversion to MAVLink MISSION_ITEM_INT messages
4. CostPredictor (RandomForestRegressor) 5-fold CV and held-out test metrics (synthetic physics dataset)
"""

import json
import os
import sys
import time
from pathlib import Path

import networkx as nx
import numpy as np
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import KFold, cross_val_score, train_test_split

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.map_engine.data_loader import DataLoader
from src.map_engine.obstacle_gen import ObstacleGenerator
from src.ml_module.cost_predictor import CostPredictor
from src.planning.algorithms import PathPlanner
from src.risk_engine.dynamic_risk import DynamicRiskEngine
from src.waypoint_converter.converter import WaypointConverter


def main():
    reports_dir = ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. Benchmark CostPredictor with explicit 5-fold CV + held-out split
    cp = CostPredictor(model_path=str(ROOT / "src" / "data" / "cache" / "cost_model.pkl"))
    np.random.seed(42)
    X, y = cp.generate_dummy_data(num_samples=1000)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    cv_r2 = float(np.mean(cross_val_score(cp.model, X_train, y_train, cv=KFold(n_splits=5, shuffle=True, random_state=42), scoring="r2")))
    cp.model.fit(X_train, y_train)
    preds = cp.model.predict(X_test)
    ml_metrics = {
        "dataset": "synthetic_physics_energy_model (n=1000)",
        "test_r2": round(float(r2_score(y_test, preds)), 4),
        "cv5_r2": round(cv_r2, 4),
        "test_mae": round(float(mean_absolute_error(y_test, preds)), 2),
        "test_rmse": round(float(root_mean_squared_error(y_test, preds)), 2),
    }

    # 2. Benchmark Route Planning on Cached San Francisco Graph
    loader = DataLoader(cache_dir=str(ROOT / "src" / "data" / "cache"))
    t0 = time.time()
    G = loader.load_graph_from_place("San Francisco, California, USA", network_type="drive")
    load_s = round(time.time() - t0, 2)

    nodes = list(G.nodes(data=True))
    # Pick two connected nodes roughly across a 3km span
    largest_cc = max(nx.strongly_connected_components(G), key=len)
    cc_nodes = [n for n, _ in nodes if n in largest_cc]
    start_node = cc_nodes[0]
    end_node = cc_nodes[min(len(cc_nodes) - 1, len(cc_nodes) // 3)]

    # Initialise base risk-weighted graph before planning baseline vs obstacle detour
    risk_engine = DynamicRiskEngine(G, cost_per_unit_dist=1.0, risk_weight=10.0)

    planner_base = PathPlanner(G)
    t_a0 = time.time()
    astar_path, astar_cost = planner_base.a_star(start_node, end_node)
    astar_ms = round((time.time() - t_a0) * 1000.0, 2)

    t_d0 = time.time()
    dijk_path, dijk_cost = planner_base.dijkstra(start_node, end_node)
    dijk_ms = round((time.time() - t_d0) * 1000.0, 2)

    # 3. Dynamic Risk Injection along midpoint of A* path -> Replan
    mid_node = astar_path[len(astar_path) // 2]
    mid_lat, mid_lon = G.nodes[mid_node]["y"], G.nodes[mid_node]["x"]
    dyn_info = risk_engine.add_obstacle(lat=mid_lat, lon=mid_lon, radius_m=250.0, risk_multiplier=100.0)
    risk_engine.recalculate_affected_edges()

    t_r0 = time.time()
    replan_path, replan_cost = PathPlanner(G).a_star(start_node, end_node)
    replan_ms = round((time.time() - t_r0) * 1000.0, 2)

    # 4. Waypoint conversion to MAVLink MISSION_ITEM_INT
    converter = WaypointConverter(default_alt_m=30.0)
    mission_items = converter.path_to_mission_items(G, replan_path[:20])

    results = {
        "graph_benchmark": {
            "city": "San Francisco, California, USA",
            "nodes": len(G.nodes),
            "edges": len(G.edges),
            "load_time_s": load_s,
            "astar_nodes": len(astar_path),
            "astar_cost": round(float(astar_cost), 2),
            "astar_ms": astar_ms,
            "dijkstra_nodes": len(dijk_path),
            "dijkstra_cost": round(float(dijk_cost), 2),
            "dijkstra_ms": dijk_ms,
            "dynamic_obstacle_replan_nodes": len(replan_path),
            "dynamic_obstacle_replan_cost": round(float(replan_cost), 2),
            "dynamic_obstacle_replan_ms": replan_ms,
            "mavlink_mission_items_generated": len(mission_items),
        },
        "cost_predictor_ml": ml_metrics,
    }

    with open(reports_dir / "benchmark_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print("=== SPECTRE BENCHMARK RESULTS ===")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

