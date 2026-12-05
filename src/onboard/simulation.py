import time
import sys
import os

# Ensure src in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.onboard.failsafe_controller import FailsafeController
from src.onboard.local_planner import LocalPlanner

def simulate_onboard_logic():
    print("--- Simulating Onboard Computer ---")
    
    # Initialize components
    fc = FailsafeController(timeout=2.0)
    lp = LocalPlanner()
    
    fc.start()
    
    # Phase 1: Normal Connection
    print("\n[SIM] Phase 1: Connected to Ground Station")
    for i in range(4):
        time.sleep(0.8)
        fc.receive_heartbeat()
        print(f"[SIM] Heartbeat received. T={i*0.8:.1f}s")
        
    # Phase 2: Connection Loss
    print("\n[SIM] Phase 2: Connection Severed!")
    time.sleep(3.0) # Wait longer than timeout (2.0s)
    
    # Check if failsafe activated
    if fc.failsafe_active:
        print("[SIM] SUCCESS: Failsafe correctly activated.")
        
        # Simulate local avoidance
        print("[SIM] Simulating Obstacle Ahead for Local Planner...")
        scan = [10.0] * 360
        # Obstacle at 0 degrees, distance 1.5m
        scan[0] = 1.5 
        angle, speed = lp.compute_vector(scan)
        print(f"[SIM] Local Planner Output -> Steering: {angle:.2f} deg, Speed: {speed}")
        
    else:
        print("[SIM] FAILURE: Failsafe did not activate.")

    fc.stop()

if __name__ == "__main__":
    simulate_onboard_logic()
