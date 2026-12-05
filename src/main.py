import os
import sys

# Ensure project root is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.map_engine.data_loader import DataLoader
from src.map_engine.obstacle_gen import ObstacleGenerator
from src.risk_engine.dynamic_risk import DynamicRiskEngine
from src.planning.algorithms import PathPlanner
from src.planning.replanner import RealTimeRePlanner
from src.utils.config import DEFAULT_LOCATION, NETWORK_TYPE
import osmnx as ox


def on_route_update(path, cost):
    """Callback invoked whenever the route is re-planned."""
    print(f"[Route Update] New path: {len(path)} nodes, cost={cost:.2f}")


def main():
    # 1. Load Map
    print("Loading map...")
    loader = DataLoader()
    G = loader.load_graph_from_place(DEFAULT_LOCATION, network_type=NETWORK_TYPE)

    nodes = list(G.nodes(data=True))
    if not nodes:
        print("Graph is empty!")
        return

    # Approximate bounds
    lats = [d["y"] for n, d in nodes]
    lons = [d["x"] for n, d in nodes]
    bounds = (max(lats), min(lats), max(lons), min(lons))

    # 2. Generate Static Obstacles
    print("Generating obstacles...")
    obs_gen = ObstacleGenerator(bounds)
    obs_gdf = obs_gen.generate_obstacles(num_obstacles=10)
    print(f"Generated {len(obs_gdf)} obstacles.")

    # 3. Initialise Dynamic Risk Engine (replaces static RiskMap)
    print("Initialising dynamic risk engine...")
    risk_engine = DynamicRiskEngine(G, cost_per_unit_dist=1.0, risk_weight=10.0)

    # Add static obstacles as dynamic no-fly zones
    for _, row in obs_gdf.iterrows():
        centroid = row.geometry.centroid
        risk_engine.add_obstacle(
            lat=centroid.y,
            lon=centroid.x,
            radius_m=150.0,
            risk_multiplier=50.0,
        )
    risk_engine.recalculate_affected_edges()

    # 4. Pick start / end nodes
    start_node = nodes[0][0]
    end_node = nodes[-1][0]

    # 5. Initial static plan
    planner = PathPlanner(G)
    path, cost = planner.a_star(start_node, end_node)

    if path:
        print(f"Initial path: {len(path)} nodes, cost={cost:.2f}")
    else:
        print("No initial path found.")
        return

    # 6. Start real-time re-planner
    replanner = RealTimeRePlanner(
        graph=G,
        risk_engine=risk_engine,
        start_node=start_node,
        end_node=end_node,
        poll_interval_s=10.0,
        on_replan=on_route_update,
    )
    replanner.start()

    # 7. Simulate a new dynamic obstacle appearing mid-flight
    print("\nSimulating new obstacle appearing...")
    mid_lat = (max(lats) + min(lats)) / 2
    mid_lon = (max(lons) + min(lons)) / 2
    obs_idx = replanner.add_obstacle_and_replan(
        lat=mid_lat, lon=mid_lon, radius_m=300.0, risk_multiplier=100.0
    )
    print(f"Added dynamic obstacle #{obs_idx} at ({mid_lat:.4f}, {mid_lon:.4f})")

    # 8. Save final route plot
    final_path = replanner.current_path or path
    try:
        fig, ax = ox.plot_graph_route(
            G, final_path,
            route_color="r", node_size=0,
            show=False, save=True, filepath="route_plan.png"
        )
        print("Route plot saved to route_plan.png.")
    except Exception as e:
        print(f"Could not plot route: {e}")

    replanner.stop()
    print("Done.")


if __name__ == "__main__":
    main()
