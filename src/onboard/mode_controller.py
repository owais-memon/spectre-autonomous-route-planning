import logging
import asyncio
from src.mavlink_bridge.connection import MAVLinkConnection
from pymavlink.dialects.v20 import ardupilotmega as mavlink2

logger = logging.getLogger(__name__)

class ModeController:
    """
    Handles switching flight modes on the ArduPilot vehicle.
    """
    def __init__(self, connection: MAVLinkConnection):
        self.conn = connection
        
        # Mappings for ArduCopter
        self.mode_map = {
            "STABILIZE": 0, "ACRO": 1, "ALT_HOLD": 2, "AUTO": 3,
            "GUIDED": 4, "LOITER": 5, "RTL": 6, "CIRCLE": 7,
            "LAND": 9, "DRIFT": 11, "POSHOLD": 16, "BRAKE": 17
        }

    async def set_mode(self, mode_name: str) -> bool:
        """
        Sends a command to change flight mode.
        """
        if mode_name not in self.mode_map:
            logger.error(f"[ModeController] Unknown mode: {mode_name}")
            return False
            
        custom_mode = self.mode_map[mode_name]
        logger.info(f"[ModeController] Setting mode to {mode_name} ({custom_mode})")
        
        target_system = self.conn.master.target_system if self.conn.master else 1
        target_component = self.conn.master.target_component if self.conn.master else 1

        msg = mavlink2.MAVLink_command_long_message(
            target_system,
            target_component,
            mavlink2.MAV_CMD_DO_SET_MODE,
            0, # confirmation
            mavlink2.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, # param1: base mode
            custom_mode, # param2: custom mode
            0, 0, 0, 0, 0 # params 3-7
        )
        
        await self.conn.send(msg)
        return True

    async def arm(self) -> bool:
        """Arm the vehicle."""
        logger.info("[ModeController] Arming vehicle...")
        target_system = self.conn.master.target_system if self.conn.master else 1
        target_component = self.conn.master.target_component if self.conn.master else 1
        
        msg = mavlink2.MAVLink_command_long_message(
            target_system,
            target_component,
            mavlink2.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            1, # param1: 1=arm, 0=disarm
            21196, # param2: force arming (magic number in APM) if needed, 0 otherwise
            0, 0, 0, 0, 0
        )
        await self.conn.send(msg)
        return True

    async def disarm(self) -> bool:
        """Disarm the vehicle."""
        logger.info("[ModeController] Disarming vehicle...")
        target_system = self.conn.master.target_system if self.conn.master else 1
        target_component = self.conn.master.target_component if self.conn.master else 1
        
        msg = mavlink2.MAVLink_command_long_message(
            target_system,
            target_component,
            mavlink2.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            0, # param1: 1=arm, 0=disarm
            0, 0, 0, 0, 0, 0
        )
        await self.conn.send(msg)
        return True
