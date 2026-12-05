from src.planning.algorithms import PathPlanner
from src.map_engine.obstacle_gen import ObstacleGenerator
from src.risk_engine.risk_map import RiskMap

class Rerouter:
    """
    Handles dynamic replanning when new obstacles or constraints arise.
    """
    def __init__(self, graph, planner: PathPlanner):
        self.graph = graph
        self.planner = planner

    def update_obstacles(self, new_obstacles_gdf):
        """
        Updates the graph with new obstacles and triggers replanning.
        """
        print("[REROUTER] New obstacles detected. Updating Risk Map...")
        # Re-run risk mapping (computationally expensive, optimize in prod)
        # In a real system, we'd locally patch the graph
        risk_map = RiskMap(self.graph, new_obstacles_gdf)
        self.graph = risk_map.add_risk_to_graph()
        
        # Update planner's graph reference
        self.planner.graph = self.graph

    def replan(self, current_node, end_node):
        """
        Calculates a new path from current location.
        """
        print(f"[REROUTER] Replanning from {current_node}...")
        path, cost = self.planner.a_star(current_node, end_node)
        return path, cost
