import pytest
import pytest_asyncio
import asyncio
from unittest.mock import MagicMock, patch

from src.mavlink_bridge.connection import MAVLinkConnection
from src.mavlink_bridge.mission_protocol import MissionProtocol
from src.mavlink_bridge.telemetry import TelemetryListener

class MockMsg:
    def __init__(self, msg_type, **kwargs):
        self.type = msg_type
        self.__dict__.update(kwargs)
    def get_type(self):
        return self.type

@pytest.fixture
def mock_connection():
    conn = MAVLinkConnection("mock")
    # Bypass actual connection
    conn._running = True
    conn.master = MagicMock()
    conn.master.target_system = 1
    conn.master.target_component = 1
    return conn

@pytest.mark.asyncio
async def test_telemetry_listener(mock_connection):
    listener = TelemetryListener(mock_connection)
    
    # Simulate GLOBAL_POSITION_INT
    msg_pos = MockMsg(
        'GLOBAL_POSITION_INT',
        lat=515000000,
        lon=-1200000,
        alt=50000,
        hdg=9000,
        vx=1000,
        vy=0
    )
    listener._on_global_pos_int(msg_pos)
    
    state = listener.get_state()
    assert state.lat == 51.5
    assert state.lon == -0.12
    assert state.alt == 50.0
    assert state.heading == 90.0
    assert state.ground_speed == 10.0

@pytest.mark.asyncio
async def test_mission_protocol_empty(mock_connection):
    mp = MissionProtocol(mock_connection)
    res = await mp.upload_mission([])
    assert res == True

@pytest.mark.asyncio
async def test_mission_protocol_upload(mock_connection):
    mp = MissionProtocol(mock_connection)
    
    items = [MagicMock(), MagicMock()]
    
    # Start upload in background
    upload_task = asyncio.create_task(mp.upload_mission(items, timeout=1.0))
    await asyncio.sleep(0.15) # Allow waypoint_clear_all_send + 0.1s delay + waypoint_count_send
    
    # Ensure clear-all and mission count were sent
    assert mock_connection.master.waypoint_clear_all_send.call_count == 1
    mock_connection.master.waypoint_count_send.assert_called_once_with(2)
    
    # Simulate requests from vehicle
    await mp._on_mission_request_int(MockMsg('MISSION_REQUEST_INT', seq=0))
    await mp._on_mission_request_int(MockMsg('MISSION_REQUEST_INT', seq=1))
    assert mock_connection.master.mav.send.call_count == 2
    
    # Simulate success ACK
    from pymavlink.dialects.v20 import ardupilotmega as mavlink2
    await mp._on_mission_ack(MockMsg('MISSION_ACK', type=mavlink2.MAV_MISSION_ACCEPTED))
    
    res = await upload_task
    assert res == True
