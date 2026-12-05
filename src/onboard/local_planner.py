import numpy as np

class LocalPlanner:
    """
    Lightweight Reactive Planner for Raspberry Pi.
    Uses Virtual Force Field (VFF) concept for simple obstacle avoidance.
    """
    def __init__(self):
        pass

    def compute_vector(self, lidar_scan):
        """
        lidar_scan: array of distances [d0, d1, ... d360]
        Returns: (steering_angle, speed)
        """
        # Simplified repulsive force calculation
        forces_x = 0
        forces_y = 0
        
        for angle, dist in enumerate(lidar_scan):
            if dist < 2.0: # Close obstacle
                # Repulsive force inversely proportional to distance
                force = 1.0 / (dist + 0.1)
                rad = np.radians(angle)
                forces_x -= force * np.cos(rad)
                forces_y -= force * np.sin(rad)
        
        # Resultant vector
        avoid_angle = np.degrees(np.arctan2(forces_y, forces_x))
        return avoid_angle, 1.0 # Constant speed

if __name__ == "__main__":
    planner = LocalPlanner()
    # Mock scan: Obstacle directly in front (0 degrees)
    scan = [10.0] * 360
    scan[0] = 1.0 # Object at 1 meter ahead
    
    angle, speed = planner.compute_vector(scan)
    print(f"Obstacle ahead. Steering: {angle:.2f} degrees")
