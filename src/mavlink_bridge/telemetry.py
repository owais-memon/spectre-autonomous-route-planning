import logging
from dataclasses import dataclass
from typing import Optional
from src.mavlink_bridge.connection import MAVLinkConnection

logger = logging.getLogger(__name__)

@dataclass
class TelemetryState:
    lat: float = 0.0 # Decimal degrees
    lon: float = 0.0 # Decimal degrees 
    alt: float = 0.0 # Meters MSL
    heading: float = 0.0 # Degrees
    ground_speed: float = 0.0 # m/s
    battery_voltage: float = 0.0
    battery_current: float = 0.0
    battery_remaining: int = 100 # %
    armed: bool = False
    flight_mode: str = "UNKNOWN"
    wind_speed: float = 0.0 # m/s
    wind_direction: float = 0.0 # deg


class TelemetryListener:
    """
    Listens to MAVLink telemetry streams and updates a shared TelemetryState object.
    """
    def __init__(self, connection: MAVLinkConnection):
        self.conn = connection
        self.state = TelemetryState()
        
        # Register for relevant messages
        self.conn.on_message('GLOBAL_POSITION_INT', self._on_global_pos_int)
        self.conn.on_message('SYS_STATUS', self._on_sys_status)
        self.conn.on_message('HEARTBEAT', self._on_heartbeat)
        self.conn.on_message('WIND', self._on_wind)

    def _on_global_pos_int(self, msg):
        """Parse GLOBAL_POSITION_INT."""
        self.state.lat = msg.lat / 1e7
        self.state.lon = msg.lon / 1e7
        self.state.alt = msg.alt / 1000.0  # mm to meters
        self.state.heading = msg.hdg / 100.0 # cdeg to deg
        
        # Calculate ground speed from vx, vy (cm/s to m/s)
        vx = msg.vx / 100.0
        vy = msg.vy / 100.0
        self.state.ground_speed = (vx**2 + vy**2)**0.5

    def _on_sys_status(self, msg):
        """Parse SYS_STATUS."""
        self.state.battery_voltage = msg.voltage_battery / 1000.0 # mV to V
        self.state.battery_current = msg.current_battery / 100.0 # cA to A
        self.state.battery_remaining = msg.battery_remaining

    def _on_heartbeat(self, msg):
        """Parse HEARTBEAT for status and flight mode."""
        from pymavlink.dialects.v20 import ardupilotmega as mavlink2
        
        self.state.armed = (msg.base_mode & mavlink2.MAV_MODE_FLAG_SAFETY_ARMED) != 0
        
        # Extract ArduCopter custom flight mode from heartbeat
        if msg.autopilot == mavlink2.MAV_AUTOPILOT_ARDUPILOTMEGA:
            # Mode mappings for ArduCopter
            mode_map = {
                0: "STABILIZE", 1: "ACRO", 2: "ALT_HOLD", 3: "AUTO",
                4: "GUIDED", 5: "LOITER", 6: "RTL", 7: "CIRCLE",
                9: "LAND", 11: "DRIFT", 16: "POSHOLD"
            }
            self.state.flight_mode = mode_map.get(msg.custom_mode, f"UNKNOWN({msg.custom_mode})")

    def _on_wind(self, msg):
        """Parse WIND."""
        self.state.wind_speed = msg.speed
        self.state.wind_direction = msg.direction

    def get_state(self) -> TelemetryState:
        return self.state
