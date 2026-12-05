import networkx as nx
import osmnx as ox
import geopandas as gpd
from shapely.geometry import Point, LineString
from src.utils.config import WEIGHT_OBSTACLE, WEIGHT_POPULATION
from src.risk_engine.cost_function import CostFunction

class RiskMap:
    """
    Integrates OSM graph with risk factors (Obstacles, NFZ, Population).
    """
    def __init__(self, graph, obstacle_gdf=None):
        self.graph = graph
        self.obstacle_gdf = obstacle_gdf
        
        # Build spatial index for obstacles if they exist
        self.sindex = None
        if self.obstacle_gdf is not None and not self.obstacle_gdf.empty:
            self.sindex = self.obstacle_gdf.sindex
    
    def add_risk_to_graph(self):
        """
        Iterates through edges and nodes to assign risk weights.
        Refines the graph by removing edges that intersect with NFZs.
        """
        print("Calculating risk map...")
        
        edges_to_remove = []
        
        # Helper to check intersection using spatial index
        def check_intersection(line_geom):
            if self.sindex is None:
                return False
                
            # Possible matches from bounding box query
            possible_matches_index = list(self.sindex.intersection(line_geom.bounds))
            possible_matches = self.obstacle_gdf.iloc[possible_matches_index]
            possible_matches_precise = possible_matches[possible_matches.intersects(line_geom)]
            
            return not possible_matches_precise.empty

        # 1. Evaluate Edges for Intersection and Cost
        # We iterate safely by creating a list of updates first or modifying in place carefully
        for u, v, key, data in self.graph.edges(keys=True, data=True):
            # Geometry usually exists for simplified graphs, but if not, create straight line
            if 'geometry' in data:
                line = data['geometry']
            else:
                u_node = self.graph.nodes[u]
                v_node = self.graph.nodes[v]
                line = LineString([(u_node['x'], u_node['y']), (v_node['x'], v_node['y'])])

            # Check intersection with Obstacles (NFZ)
            if check_intersection(line):
                edges_to_remove.append((u, v, key))
                continue

            # 2. Calculate Attribute-based Risk (Population)
            length = data.get('length', 1.0)
            highway = data.get('highway', 'unknown')
            
            # Simple heuristic for population risk
            pop_risk = 1.0
            if highway in ['primary', 'trunk', 'motorway']:
                pop_risk = 2.0  # High risk
            elif highway in ['secondary', 'tertiary']:
                 pop_risk = 1.5
            elif highway in ['residential', 'living_street']:
                pop_risk = 1.2
            
            # Calculate total weight using CostFunction
            # Passing 1.0 as cost_per_unit and using a config weight for risk
            # For now hardcoding risk_weight=10.0 or utilizing config if imported
            total_cost = CostFunction.calculate_cost(
                distance=length,
                risk_score=pop_risk,
                cost_per_unit_dist=1.0,
                risk_weight=WEIGHT_POPULATION if 'WEIGHT_POPULATION' in globals() else 10.0
            )
            
            data['weight'] = total_cost
            data['risk_score'] = pop_risk

        if edges_to_remove:
            print(f"Removing {len(edges_to_remove)} edges due to NFZ intersection.")
            self.graph.remove_edges_from(edges_to_remove)

        return self.graph
