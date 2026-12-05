import pytest
import pytest_asyncio
import asyncio
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.mavlink_bridge.connection import MAVLinkConnection
from src.mavlink_bridge.mission_protocol import MissionProtocol
from src.mavlink_bridge.telemetry import TelemetryListener

try:
    from dronekit_sitl import SITL
    HAS_SITL = True
except ImportError:
    HAS_SITL = False

@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_SITL, reason="dronekit_sitl not installed")
async def test_sitl_full_pipeline():
    """
    End-to-End SITL Integration Test.
    Boots ArduPilot Copter SITL, uploads a simple mission, and verifies telemetry.
    """
    import logging
    logging.basicConfig(level=logging.DEBUG)
    
    sitl = SITL()
    sitl.download('copter', '3.3', verbose=False)
    sitl_args = ['-I0', '--model', 'quad', '--home=-35.363261,149.165230,584,353']
    sitl.launch(sitl_args, await_ready=True, restart=True)
    
    connection_string = sitl.connection_string()
    
    # Connect
    conn = MAVLinkConnection(connection_string, source_system=255, source_component=190)
    listener = TelemetryListener(conn)
    mission_protocol = MissionProtocol(conn)
    
    try:
        await conn.connect()
        await asyncio.sleep(2) # Give it time to receive heartbeats
        
        state = listener.get_state()
        assert state is not None
        assert state.flight_mode is not None
        
        # We simulate a plan by creating some MAVLink mission items
        from pymavlink.dialects.v20 import ardupilotmega as mavlink2
        
        items = []
        home_lat = -35.363261
        home_lon = 149.165230
        
        item0 = mavlink2.MAVLink_mission_item_message(
            conn.master.target_system, conn.master.target_component, 0,
            mavlink2.MAV_FRAME_GLOBAL_RELATIVE_ALT,
            mavlink2.MAV_CMD_NAV_WAYPOINT,
            0, 1, 0, 0, 0, 0,
            home_lat, home_lon, 0.0
        )
        items.append(item0)
        
        # Takeoff waypoint
        item1 = mavlink2.MAVLink_mission_item_message(
            conn.master.target_system, conn.master.target_component, 1,
            mavlink2.MAV_FRAME_GLOBAL_RELATIVE_ALT,
            mavlink2.MAV_CMD_NAV_TAKEOFF,
            0, 1, 0, 0, 0, 0,
            home_lat, home_lon, 20.0
        )
        items.append(item1)
        
        # Move forward a bit
        item2 = mavlink2.MAVLink_mission_item_message(
            conn.master.target_system, conn.master.target_component, 2,
            mavlink2.MAV_FRAME_GLOBAL_RELATIVE_ALT,
            mavlink2.MAV_CMD_NAV_WAYPOINT,
            0, 1, 0, 0, 0, 0,
            -35.362261, 149.166230, 20.0
        )
        items.append(item2)
        
        # RTL
        item3 = mavlink2.MAVLink_mission_item_message(
            conn.master.target_system, conn.master.target_component, 3,
            mavlink2.MAV_FRAME_MISSION,
            mavlink2.MAV_CMD_NAV_RETURN_TO_LAUNCH,
            0, 1, 0, 0, 0, 0,
            0, 0, 0.0
        )
        items.append(item3)
        
        success = await mission_protocol.upload_mission(items, timeout=10.0)
        assert success, "Mission upload failed"
        
        # Verify Telemetry feed is live and risk features can be updated
        for _ in range(15):
            state = listener.get_state()
            if state.lat != 0.0:
                break
            await asyncio.sleep(1.0)
            
        assert state.lat != 0.0, "Latitude should be populated from SITL"
        assert state.lon != 0.0, "Longitude should be populated from SITL"
        
        # We will not simulate arming and flying in this quick test because it takes ~30-60s 
        # and depends on EK3/GPS locks which are slow in SITL.
        
    finally:
        await conn.close()
        sitl.stop()
