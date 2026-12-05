# Spectre GCS Plugin for Mission Planner

## Overview
This directory contains the IronPython scripts used to integrate Spectre with ArduPilot Mission Planner.

## Installation
1. Start **Mission Planner**.
2. Go to the **Flight Data** or **Simulation** tab.
3. Open the **Scripts** tab (usually hidden in the Actions/Status panel or activated via `Ctrl+F`).
4. Load the `spectre_plugin.py` script.
5. In order to run the plugin, you must have the `gcs_bridge` FastAPI service running locally on the same machine.

## Prerequisites
- The Spectre GCS Bridge service must be running (`uvicorn src.gcs_bridge.service:app --port 8000`).
- The vehicle must have a valid GPS lock (Home position set).

## Features
- **Plan Route**: Sends the current Home and target coordinate to the Spectre planner. Spectre computes the safest trajectory and automatically uploads it to the vehicle over MAVLink.
- **Dynamic Replan**: Simulates the detection of a dynamic obstacle, sends the data to Spectre, which recalculates edge weights and pushes a new path to the vehicle seamlessly.
