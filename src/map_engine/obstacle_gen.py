import random
from shapely.geometry import Point, Polygon
import geopandas as gpd

class ObstacleGenerator:
    """
    Generates synthetic obstacles (No-Fly Zones, Tall Buildings) as polygons.
    """
    def __init__(self, bounds):
        """
        bounds: tuple (north, south, east, west) from osmnx.graph_to_gdfs
        """
        self.north, self.south, self.east, self.west = bounds

    def generate_obstacles(self, num_obstacles=5, max_radius=0.005):
        """
        Generates random circular/polygonal obstacles within the bounds.
        
        Args:
            num_obstacles (int): Number of obstacles to generate.
            max_radius (float): Maximum radius in degrees (approx 0.001 deg ~ 111m).
            
        Returns:
            gpd.GeoDataFrame: A GeoDataFrame containing the obstacles.
        """
        obstacles = []
        for _ in range(num_obstacles):
            # Random center
            lat = random.uniform(self.south, self.north)
            lon = random.uniform(self.west, self.east)
            radius = random.uniform(0.001, max_radius)
            
            # Create a simple circular buffer as polygon
            center = Point(lon, lat)
            poly = center.buffer(radius) 
            obstacles.append({'geometry': poly, 'risk_level': 1.0}) # 1.0 = Max Risk (NFZ)

        gdf = gpd.GeoDataFrame(obstacles, crs="EPSG:4326")
        return gdf

if __name__ == "__main__":
    # Test
    # Fake bounds for testing
    gen = ObstacleGenerator((37.8, 37.7, -122.4, -122.5))
    obs = gen.generate_obstacles()
    print(f"Generated {len(obs)} obstacles.")
