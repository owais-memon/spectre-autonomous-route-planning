import time
import asyncio
from dronekit_sitl import SITL
import sys
import os

# Add root to pythonpath
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from src.mavlink_bridge.connection import MAVLinkConnection
from src.mavlink_bridge.telemetry import TelemetryListener

async def main():
    print("========================================")
    print("Spectre Headless SITL Simulation Sandbox")
    print("========================================")
    print("[SITL] Booting Virtual ArduCopter Physics Engine...")
    
    sitl = SITL()
    # Downloads binary if completely missing
    sitl.download('copter', '3.3', verbose=True)
    sitl_args = ['-I0', '--model', 'quad', '--home=-35.363261,149.165230,584,353']
    sitl.launch(sitl_args, await_ready=True, restart=True)
    
    connection_string = sitl.connection_string()
    print(f"[SITL] Virtual Drone running at MAVLink Endpoint: {connection_string}")
    print("----------------------------------------")
    
    # 1. Connect Spectre Bridge to Virtual Drone
    conn = MAVLinkConnection(connection_string, source_system=255, source_component=190)
    listener = TelemetryListener(conn)
    
    await conn.connect()
    print("[Spectre MAVLink Bridge] Synchronised with Virtual Drone.")
    print("[Spectre MAVLink Bridge] Fetching Telemetry...\n")
    
    # Poll for 15 seconds to see incoming data streaming directly from ArduPilot C++ engine
    for i in range(15):
        state = listener.get_state()
        print(f"[{i+1}/15] GPS: {state.lat:.5f}, {state.lon:.5f} | Alt: {state.alt:.2f}m | Battery: {state.battery_voltage:.2f}V ({state.battery_remaining}%) | Mode: {state.flight_mode} | Armed: {state.armed}")
        await asyncio.sleep(1)

    print("\n[SITL] Terminating Engine...")
    await conn.close()
    sitl.stop()
    print("[SITL] Offline.")

if __name__ == "__main__":
    asyncio.run(main())
