import osmnx as ox
import networkx as nx
import os
from src.utils.config import CACHE_DIR

class DataLoader:
    """
    Handles loading of map data from OpenStreetMap via OSMnx.
    Supports caching to avoid repeated API calls.
    """
    
    def __init__(self, cache_dir=CACHE_DIR):
        self.cache_dir = cache_dir
        self.graph = None

    def load_graph_from_place(self, place_name, network_type='drive'):
        """
        Downloads a graph from OSM for a specified place name.
        """
        print(f"Fetching graph for: {place_name}...")
        try:
            # Check cache first (simplified cache logic)
            # Sanitize filename
            safe_name = "".join([c if c.isalnum() else "_" for c in place_name])
            filename = f"{safe_name}_{network_type}.graphml"
            filepath = os.path.join(self.cache_dir, filename)
            
            # Ensure cache dir exists
            os.makedirs(self.cache_dir, exist_ok=True)
            
            if os.path.exists(filepath):
                print(f"Loading from cache: {filepath}")
                self.graph = ox.load_graphml(filepath)
            else:
                self.graph = ox.graph_from_place(place_name, network_type=network_type)
                print(f"Saving to cache: {filepath}")
                ox.save_graphml(self.graph, filepath)
                
            return self.graph
        except Exception as e:
            print(f"Error loading graph: {e}")
            raise

    def load_graph_from_point(self, center_point, dist=1000, network_type='drive'):
        """
        Downloads a graph from OSM within a radius of a center point (lat, lon).
        
        Args:
            center_point (tuple): (lat, lon)
            dist (int): Distance in meters
            network_type (str): Type of street network
        """
        print(f"Fetching graph for point: {center_point} radius: {dist}m...")
        try:
            self.graph = ox.graph_from_point(center_point, dist=dist, network_type=network_type)
            return self.graph
        except Exception as e:
            print(f"Error loading graph: {e}")
            raise

    def get_graph(self):
        return self.graph

if __name__ == "__main__":
    # Test
    loader = DataLoader()
    # Fixed Test
    G = loader.load_graph_from_place("Palo Alto, California")
    print(f"Graph loaded with {len(G.nodes)} nodes and {len(G.edges)} edges.")
