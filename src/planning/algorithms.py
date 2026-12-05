import networkx as nx
import heapq

class PathPlanner:
    """
    Implements A* and Dijkstra pathfinding on the risk-weighted graph.
    """
    def __init__(self, graph):
        self.graph = graph

    def a_star(self, start_node, end_node, weight='weight'):
        """
        Computes the shortest path using A* algorithm.
        """
        print(f"Planning A* path from {start_node} to {end_node}...")
        try:
            path = nx.astar_path(self.graph, start_node, end_node, heuristic=self.heuristic, weight=weight)
            cost = nx.path_weight(self.graph, path, weight=weight)
            return path, cost
        except nx.NetworkXNoPath:
            print("No path found!")
            return None, float('inf')

    def dijkstra(self, start_node, end_node, weight='weight'):
        """
        Computes the shortest path using Dijkstra's algorithm.
        """
        print(f"Planning Dijkstra path from {start_node} to {end_node}...")
        try:
            path = nx.dijkstra_path(self.graph, start_node, end_node, weight=weight)
            cost = nx.path_weight(self.graph, path, weight=weight)
            return path, cost
        except nx.NetworkXNoPath:
            print("No path found!")
            return None, float('inf')

    def heuristic(self, u, v):
        """
        Heuristic for A*: Approximated distance between two nodes.
        Uses a locally flat earth approximation (Euclidean on lat/lon scaled by cosine of lat).
        """
        u_node = self.graph.nodes[u]
        v_node = self.graph.nodes[v]
        
        dw = u_node['x'] - v_node['x']
        dh = u_node['y'] - v_node['y']
        
        # Simple scaling for latitude (approx for mid-latitudes, or use mean lat)
        # 1 deg lat (y) ~= 111 km
        # 1 deg lon (x) ~= 111 * cos(lat) km
        import math
        mean_lat = (u_node['y'] + v_node['y']) / 2.0
        scale_x = math.cos(math.radians(mean_lat))
        
        # We start to approximate "meters" or proportional cost
        # If the graph weights are in meters, we should return meters here.
        # OSMNx 'length' is in meters. So we need roughly meters.
        # 1 deg ~= 111,139 meters
        DEG_TO_M = 111139.0
        
        dist_sq = (dw * scale_x) ** 2 + dh ** 2
        return (dist_sq ** 0.5) * DEG_TO_M

if __name__ == "__main__":
    pass
