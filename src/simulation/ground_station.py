import time
import threading
import sys
import os

# Ensure src is in root path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.simulation.comms_bridge import CommsBridge
from src.planning.rerouter import Rerouter
from src.planning.algorithms import PathPlanner
from src.map_engine.data_loader import DataLoader
from src.map_engine.obstacle_gen import ObstacleGenerator
from src.utils.config import DEFAULT_LOCATION

class GroundStation:
    """
    Central Controller running on the PC.
    Monitors drone, plans routes, and handles re-routing.
    """
    def __init__(self):
        self.comms = CommsBridge(failure_rate=0.05)
        self.mission_active = False
        
        # Initialize Route Components
        self.loader = DataLoader()
        self.graph = self.loader.load_graph_from_place(DEFAULT_LOCATION)
        self.planner = PathPlanner(self.graph)
        self.rerouter = Rerouter(self.graph, self.planner)

    def start_mission(self):
        print("Starting Ground Station...")
        self.comms.start()
        self.mission_active = True
        
        # Simulating a mission loop
        step = 0
        try:
            while self.mission_active:
                step += 1
                telemetry = self.comms.get_telemetry()
                
                if telemetry:
                    # trigger random "new obstacle" event
                    if step == 5:
                        print("[GS] EVENT: New Weather Obstacle Reported!")
                        # Mock bounds
                        bounds = (37.8, 37.7, -122.3, -122.5) 
                        obs_gen = ObstacleGenerator(bounds)
                        new_obs = obs_gen.generate_obstacles(num_obstacles=2)
                        
                        self.rerouter.update_obstacles(new_obstacles_gdf=new_obs)
                        # Replan (using arbitrary nodes for demo)
                        nodes = list(self.graph.nodes())
                        self.rerouter.replan(nodes[0], nodes[-1])
                        
                else:
                    print("[GS] HEARTBEAT LOST! Drone should be in Failsafe mode.")
                
                if step > 10:
                    print("[GS] Mission Complete.")
                    break
                    
                time.sleep(1)
        except KeyboardInterrupt:
            print("Stopping mission...")
        finally:
            self.comms.stop()

if __name__ == "__main__":
    gs = GroundStation()
    gs.start_mission()
