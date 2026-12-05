# Spectre Mission Planner Integration Plugin
# Language: Python 3 (Mission Planner 1.3.83+ Scripting Tab)

import sys
import clr
import System
import urllib.request
import urllib.error
import json
import threading
import time

clr.AddReference("MissionPlanner")
import MissionPlanner
from MissionPlanner import MainV2
from System.Windows.Forms import MessageBox, DialogResult, MessageBoxButtons

# Configuration
SPECTRE_API_URL = "http://localhost:8000/api"

def show_message(msg):
    MessageBox.Show(msg, "Spectre Plugin")

def plan_with_spectre():
    """
    Called when operator requests a plan from Spectre.
    Posts the current Home and target (e.g., current Guided point or a default point)
    to the Spectre fastAPI /plan endpoint.
    """
    try:
        # Get start location from current vehicle position or home
        start_lat = MainV2.cs.lat
        start_lon = MainV2.cs.lng
        
        if start_lat == 0 and start_lon == 0:
            show_message("Vehicle has no valid location!")
            return

        # Target (For demo, we prompt or use a hardcoded offset. In real use, read from map click)
        # Using a slight variation of the current location as the end point for this example snippet
        end_lat = start_lat + 0.005
        end_lon = start_lon + 0.005

        request_data = {
            "start_lat": start_lat,
            "start_lon": start_lon,
            "end_lat": end_lat,
            "end_lon": end_lon,
            "altitude_m": MainV2.cs.alt if MainV2.cs.alt > 0 else 50.0
        }

        # Send request
        payload = json.dumps(request_data).encode('utf-8')
        req = urllib.request.Request(
            SPECTRE_API_URL + "/plan",
            data=payload,
            headers={'Content-Type': 'application/json'}
        )
        response = urllib.request.urlopen(req)
        resp_data = json.loads(response.read().decode('utf-8'))

        if "error" in resp_data:
            show_message("Spectre Planning Error: " + resp_data["error"])
        else:
            show_message("Spectre planned a route with %d waypoints.\nCost: %.2f\nCheck vehicle mission." % 
                         (resp_data["nodes_count"], resp_data["cost"]))

    except Exception as e:
        show_message("Error contacting Spectre GCS Bridge: " + str(e))

def trigger_replan():
    """
    Trigger dynamic replan when operator adds a high-risk zone manually.
    """
    try:
        # For demo, add an obstacle directly in front of the vehicle
        obs_lat = MainV2.cs.lat + 0.001
        obs_lon = MainV2.cs.lng + 0.001
        
        request_data = {
            "add_obstacle_lat": obs_lat,
            "add_obstacle_lon": obs_lon,
            "obstacle_radius_m": 100.0,
            "risk_multiplier": 5.0
        }
        
        payload = json.dumps(request_data).encode('utf-8')
        req = urllib.request.Request(
            SPECTRE_API_URL + "/replan",
            data=payload,
            headers={'Content-Type': 'application/json'}
        )
        response = urllib.request.urlopen(req)
        resp_data = json.loads(response.read().decode('utf-8'))
        
        show_message("Spectre Replanning Triggered!\nObstacle Added.")
    except Exception as e:
        show_message("Error sending replan command: " + str(e))

# Setup Plugin Menu (Mission Planner Python Integration)
print("Spectre Plugin Loaded Successfully.")
# In MP context, typically we can bind to forms or just run. 
# Script can be run from the Script tab to trigger these functions:

# plan_with_spectre()
# trigger_replan()
