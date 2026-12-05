import pytest
import asyncio
from unittest.mock import MagicMock, patch

from src.mavlink_bridge.connection import MAVLinkConnection
from src.onboard.mode_controller import ModeController
from src.onboard.failsafe_controller import FailsafeController

class MockMsg:
    def __init__(self, msg_type, **kwargs):
        self.type = msg_type
        self.__dict__.update(kwargs)

    def get_type(self):
        return self.type

@pytest.fixture
def mock_connection():
    conn = MAVLinkConnection("mock")
    conn._running = True
    conn.master = MagicMock()
    conn.master.target_system = 1
    conn.master.target_component = 1
    return conn

@pytest.mark.asyncio
async def test_set_mode(mock_connection):
    mode_ctrl = ModeController(mock_connection)
    
    # Valid mode
    res = await mode_ctrl.set_mode("RTL")
    assert res == True
    assert mock_connection.master.mav.send.call_count == 1
    
    # Invalid mode
    res = await mode_ctrl.set_mode("INVALID_FOO")
    assert res == False

@pytest.mark.asyncio
async def test_failsafe_heartbeat(mock_connection):
    # Failsafe controller relies on threads for timeouts,
    # but we can just test the heartbeat reception logic.
    fc = FailsafeController(timeout=1.0, mavlink_conn=mock_connection)
    
    # Trigger MAVLink receive
    from pymavlink.dialects.v20 import ardupilotmega as mavlink2
    msg = MockMsg('HEARTBEAT', type=mavlink2.MAV_TYPE_GCS)
    
    fc.failsafe_active = True
    fc._on_mavlink_heartbeat(msg)
    
    assert fc.failsafe_active == False
