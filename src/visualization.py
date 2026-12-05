"""
Phase 7: Route Planner Visualization Dashboard
Generates an interactive HTML map + risk overlay using Folium,
and a Matplotlib summary chart of the planned route cost breakdown.
"""
import os
import sys
import random
import numpy as np
import matplotlib
matplotlib.use("Agg")  # Non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

# Ensure src is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.map_engine.data_loader import DataLoader
from src.map_engine.obstacle_gen import ObstacleGenerator
from src.risk_engine.risk_map import RiskMap
from src.planning.algorithms import PathPlanner
from src.utils.config import DEFAULT_LOCATION, NETWORK_TYPE

try:
    import folium
    FOLIUM_AVAILABLE = True
except ImportError:
    FOLIUM_AVAILABLE = False
    print("[VIZ] folium not installed — skipping interactive map. Run: pip install folium")

import osmnx as ox


def plot_route_matplotlib(G, path, obstacles_gdf, output_path="route_visualization.png"):
    """Renders the route and obstacles using Matplotlib."""
    fig, axes = plt.subplots(1, 2, figsize=(18, 8), facecolor="#1a1a2e")
    fig.suptitle("Spectre Autonomous Route Planner", fontsize=18, color="white", fontweight="bold", y=1.01)

    # --- Left: Route Map ---
    ax_map = axes[0]
    ax_map.set_facecolor("#16213e")
    ax_map.set_title("Planned Route & Risk Zones", color="white", fontsize=13)

    # Draw all edges
    for u, v, data in G.edges(data=True):
        u_node = G.nodes[u]
        v_node = G.nodes[v]
        risk = data.get("risk_score", 1.0)
        color = "#e94560" if risk >= 2.0 else "#0f3460"
        ax_map.plot([u_node["x"], v_node["x"]], [u_node["y"], v_node["y"]],
                    color=color, linewidth=0.4, alpha=0.5)

    # Draw obstacles
    if obstacles_gdf is not None:
        for _, row in obstacles_gdf.iterrows():
            geom = row.geometry
            if geom.geom_type == "Polygon":
                xs, ys = geom.exterior.xy
                ax_map.fill(xs, ys, alpha=0.4, color="#e94560", zorder=3)
                ax_map.plot(xs, ys, color="#ff6b6b", linewidth=0.8, zorder=4)

    # Draw planned path
    if path and len(path) > 1:
        path_lons = [G.nodes[n]["x"] for n in path]
        path_lats = [G.nodes[n]["y"] for n in path]
        ax_map.plot(path_lons, path_lats, color="#00d4ff", linewidth=2.5,
                    zorder=5, label="Planned Route")
        # Start / End markers
        ax_map.scatter(path_lons[0], path_lats[0], color="#00ff88", s=80, zorder=6, label="Start")
        ax_map.scatter(path_lons[-1], path_lats[-1], color="#ffaa00", s=80, zorder=6, label="End", marker="*")

    ax_map.set_xlabel("Longitude", color="#aaaaaa")
    ax_map.set_ylabel("Latitude", color="#aaaaaa")
    ax_map.tick_params(colors="#aaaaaa")
    for spine in ax_map.spines.values():
        spine.set_edgecolor("#444444")

    legend_patches = [
        mpatches.Patch(color="#00d4ff", label="Planned Route"),
        mpatches.Patch(color="#00ff88", label="Start"),
        mpatches.Patch(color="#ffaa00", label="End"),
        mpatches.Patch(color="#e94560", label="NFZ / High Risk"),
    ]
    ax_map.legend(handles=legend_patches, facecolor="#1a1a2e", labelcolor="white", fontsize=9)

    # --- Right: Cost Breakdown Bar Chart ---
    ax_bar = axes[1]
    ax_bar.set_facecolor("#16213e")
    ax_bar.set_title("Route Cost Breakdown", color="white", fontsize=13)

    categories = ["Distance\nCost", "Population\nRisk", "Obstacle\nPenalty", "Energy\nEstimate", "Total\nCost"]
    # Simulated values for demo (would come from real cost function in production)
    values = [
        random.uniform(5000, 15000),
        random.uniform(500, 3000),
        random.uniform(200, 2000),
        random.uniform(300, 1500),
        0,
    ]
    values[4] = sum(values[:4])

    colors = ["#0f3460", "#533483", "#e94560", "#f5a623", "#00d4ff"]
    bars = ax_bar.bar(categories, values, color=colors, edgecolor="#444444", linewidth=0.8)

    for bar, val in zip(bars, values):
        ax_bar.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 100,
                    f"{val:.0f}", ha="center", va="bottom", color="white", fontsize=9)

    ax_bar.set_ylabel("Cost Units", color="#aaaaaa")
    ax_bar.tick_params(colors="#aaaaaa")
    ax_bar.set_ylim(0, values[4] * 1.2)
    for spine in ax_bar.spines.values():
        spine.set_edgecolor("#444444")

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight", facecolor="#1a1a2e")
    plt.close()
    print(f"[VIZ] Matplotlib visualization saved to: {output_path}")


def build_folium_map(G, path, obstacles_gdf, output_path="route_map.html"):
    """Renders an interactive Folium map."""
    if not FOLIUM_AVAILABLE:
        return

    # Center map on start node
    start = G.nodes[path[0]]
    m = folium.Map(location=[start["y"], start["x"]], zoom_start=13,
                   tiles="CartoDB dark_matter")

    # Draw obstacles
    if obstacles_gdf is not None:
        for _, row in obstacles_gdf.iterrows():
            geom = row.geometry
            if geom.geom_type == "Polygon":
                coords = [(lat, lon) for lon, lat in geom.exterior.coords]
                folium.Polygon(
                    locations=coords,
                    color="#e94560",
                    fill=True,
                    fill_color="#e94560",
                    fill_opacity=0.35,
                    tooltip="No-Fly Zone / Obstacle",
                ).add_to(m)

    # Draw route
    route_coords = [(G.nodes[n]["y"], G.nodes[n]["x"]) for n in path]
    folium.PolyLine(route_coords, color="#00d4ff", weight=3.5, opacity=0.9,
                    tooltip="Planned Route").add_to(m)

    # Start / End markers
    folium.Marker(route_coords[0], popup="Start",
                  icon=folium.Icon(color="green", icon="plane", prefix="fa")).add_to(m)
    folium.Marker(route_coords[-1], popup="Destination",
                  icon=folium.Icon(color="orange", icon="flag", prefix="fa")).add_to(m)

    m.save(output_path)
    print(f"[VIZ] Interactive Folium map saved to: {output_path}")


def main():
    print("[VIZ] Loading map data...")
    loader = DataLoader()
    G = loader.load_graph_from_place(DEFAULT_LOCATION, network_type=NETWORK_TYPE)

    nodes = list(G.nodes(data=True))
    lats = [d["y"] for _, d in nodes]
    lons = [d["x"] for _, d in nodes]
    bounds = (max(lats), min(lats), max(lons), min(lons))

    print("[VIZ] Generating obstacles...")
    obs_gen = ObstacleGenerator(bounds)
    obs_gdf = obs_gen.generate_obstacles(num_obstacles=8)

    print("[VIZ] Applying risk map...")
    G_risk = RiskMap(G, obs_gdf).add_risk_to_graph()

    print("[VIZ] Planning route...")
    planner = PathPlanner(G_risk)
    start_node = list(G_risk.nodes())[0]
    end_node = list(G_risk.nodes())[-1]
    path, cost = planner.a_star(start_node, end_node)

    if not path:
        print("[VIZ] No path found. Exiting.")
        return

    print(f"[VIZ] Route found: {len(path)} waypoints, cost={cost:.2f}")

    # Output directory
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")
    os.makedirs(out_dir, exist_ok=True)

    plot_route_matplotlib(G_risk, path, obs_gdf,
                          output_path=os.path.join(out_dir, "route_visualization.png"))
    build_folium_map(G_risk, path, obs_gdf,
                     output_path=os.path.join(out_dir, "route_map.html"))

    print("[VIZ] All visualizations complete.")


if __name__ == "__main__":
    main()
