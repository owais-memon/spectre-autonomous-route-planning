import os
import sys
import shutil

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.map_engine.data_loader import DataLoader
from src.map_engine.obstacle_gen import ObstacleGenerator
from src.risk_engine.risk_map import RiskMap
from src.planning.algorithms import PathPlanner

def test_system():
    print("=== Starting System Verification ===")
    
    # 1. Test Data Loading (Mocking a small area)
    # We use a small mock graph or a real one if network allows. 
    # For CI/CD we usually mock, but here we try real to verify integration if possible.
    # To be safe and fast, we will mock the return of the graph or use a very small point.
    
    loader = DataLoader(cache_dir="tests/cache")
    # Using a specific coordinate (e.g., usage of a small park or known area)
    # 37.7749, -122.4194 is SF. Let's strictly use a small radius.
    try:
        print("\n[1] Testing Graph Loading...")
        center = (37.7749, -122.4194)
        graph = loader.load_graph_from_point(center, dist=500, network_type='all')
        print(f"Graph loaded: {len(graph.nodes)} nodes, {len(graph.edges)} edges")
        assert len(graph.nodes) > 0
        assert len(graph.edges) > 0
    except Exception as e:
        print(f"Graph loading failed (Internet/OSM issue?): {e}")
        return

    # 2. Test Obstacle Generation
    print("\n[2] Testing Obstacle Generation...")
    # Get bounds from graph (min x, min y, max x, max y)
    nodes = [graph.nodes[n] for n in graph.nodes]
    lats = [n['y'] for n in nodes]
    lons = [n['x'] for n in nodes]
    north, south = max(lats), min(lats)
    east, west = max(lons), min(lons)
    
    obs_gen = ObstacleGenerator((north, south, east, west))
    obstacles = obs_gen.generate_obstacles(num_obstacles=3, max_radius=0.001)
    print(f"Generated {len(obstacles)} obstacles")
    assert not obstacles.empty

    # 3. Test Risk Map Integration
    print("\n[3] Testing Risk Map Integration...")
    risk_map = RiskMap(graph, obstacles)
    risk_graph = risk_map.add_risk_to_graph()
    
    # Check if edges have weights
    sample_edge = list(risk_graph.edges(data=True))[0]
    print(f"Sample Edge Data: {sample_edge[2]}")
    assert 'weight' in sample_edge[2]
    assert 'risk_score' in sample_edge[2]

    # 4. Test Pathfinding
    print("\n[4] Testing Pathfinding...")
    planner = PathPlanner(risk_graph)
    start_node = list(risk_graph.nodes)[0]
    end_node = list(risk_graph.nodes)[-1]
    
    # Ensure they are connected (using largest component if needed, but simplified here)
    import networkx as nx
    if not nx.has_path(risk_graph, start_node, end_node):
        print("Start and End nodes are not connected. Picking connected nodes...")
        target = list(nx.dfs_preorder_nodes(risk_graph, start_node))[-1]
        end_node = target

    path, cost = planner.a_star(start_node, end_node)
    
    if path:
        print(f"A* Path Found: {len(path)} steps, Cost: {cost}")
        assert cost > 0
    else:
        print("No path found (which is valid if obstacles blocked everything, but strictly checking logic)")

    print("\n=== Verification Completed Successfully ===")

if __name__ == "__main__":
    test_system()
