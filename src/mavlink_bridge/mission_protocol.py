import asyncio
import logging
from typing import List, Optional
from pymavlink.dialects.v20 import ardupilotmega as mavlink2
from src.mavlink_bridge.connection import MAVLinkConnection

logger = logging.getLogger(__name__)

class MissionProtocol:
    """
    Handles MAVLink Mission Microservice protocol for uploading/downloading waypoints.
    """
    def __init__(self, connection: MAVLinkConnection):
        self.conn = connection
        self.conn.on_message('MISSION_REQUEST_INT', self._on_mission_request_int)
        self.conn.on_message('MISSION_REQUEST', self._on_mission_request_int) # Fallback
        self.conn.on_message('MISSION_ACK', self._on_mission_ack)
        self.conn.on_message('MISSION_CURRENT', self._on_mission_current)
        
        # State for current upload
        self._uploading = False
        self._upload_items: List[mavlink2.MAVLink_mission_item_int_message] = []
        self._upload_future: Optional[asyncio.Future] = None
        
        self.current_waypoint = 0

    async def upload_mission(self, items: List[mavlink2.MAVLink_mission_item_int_message], timeout=10.0) -> bool:
        """
        Upload a list of mission items to the vehicle.
        Uses the MISSION_ITEM_INT protocol.
        """
        if self._uploading:
            logger.warning("[MissionProtocol] Upload already in progress.")
            return False
            
        if not items:
            logger.warning("[MissionProtocol] Empty mission list.")
            return True

        self._uploading = True
        self._upload_items = items
        self._upload_future = asyncio.get_event_loop().create_future()
        
        target_system = self.conn.master.target_system if self.conn.master else 1
        target_component = self.conn.master.target_component if self.conn.master else 1

        logger.info(f"[MissionProtocol] Starting mission upload ({len(items)} items)")
        
        # 1. Clear existing mission and Send MISSION_COUNT
        # Use waypoint_count_send to handle MAVLink 1/2 compatibility automatically
        if self.conn.master:
            self.conn.master.waypoint_clear_all_send()
            await asyncio.sleep(0.1) # Small delay for clear all
            self.conn.master.waypoint_count_send(len(items))
        
        # 2. Wait for successful upload or timeout
        try:
            result = await asyncio.wait_for(self._upload_future, timeout=timeout)
            return result
        except asyncio.TimeoutError:
            logger.error("[MissionProtocol] Mission upload timed out.")
            return False
        finally:
            self._uploading = False
            self._upload_items = []

    async def _on_mission_request_int(self, msg):
        """Handle request for specific mission item."""
        if not self._uploading:
            return
            
        seq = msg.seq
        logger.debug(f"[MissionProtocol] Vehicle requested item {seq}")
        
        if 0 <= seq < len(self._upload_items):
            item_msg = self._upload_items[seq]
            await self.conn.send(item_msg)
            logger.debug(f"[MissionProtocol] Sent item {seq}")
        else:
            logger.error(f"[MissionProtocol] Requested invalid sequence {seq}")

    async def _on_mission_ack(self, msg):
        """Handle mission ack, marking completion or failure."""
        if not self._uploading or self._upload_future is None or self._upload_future.done():
            return
            
        if msg.type == mavlink2.MAV_MISSION_ACCEPTED:
            logger.info("[MissionProtocol] Mission accepted by vehicle.")
            self._upload_future.set_result(True)
        else:
            logger.error(f"[MissionProtocol] Mission upload failed with code {msg.type}")
            self._upload_future.set_result(False)

    async def _on_mission_current(self, msg):
        """Update current waypoint index."""
        self.current_waypoint = msg.seq
