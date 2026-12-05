import pytest
from unittest.mock import MagicMock
from src.risk_engine.telemetry_feeder import TelemetryFeeder
from src.mavlink_bridge.telemetry import TelemetryState

def test_telemetry_feeder_updates_risk():
    mock_listener = MagicMock()
    mock_risk_engine = MagicMock()
    
    state = TelemetryState(battery_remaining=40, flight_mode="AUTO")
    state.wind_speed = 10.0
    mock_listener.get_state.return_value = state
    
    feeder = TelemetryFeeder(mock_listener, mock_risk_engine, update_interval=0.1)
    feeder.start()
    
    import time
    time.sleep(0.3)
    feeder.stop()
    
    mock_risk_engine.update_from_telemetry.assert_called_with(state)
