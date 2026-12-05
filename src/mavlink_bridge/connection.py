import asyncio
import logging
from typing import Optional, Callable, Dict, List
import time

from pymavlink import mavutil
from pymavlink.dialects.v20 import ardupilotmega as mavlink2

logger = logging.getLogger(__name__)

class MAVLinkConnection:
    """
    Async wrapper around pymavlink to manage communication with ArduPilot/GCS.
    """
    def __init__(self, connection_string: str, source_system: int = 255, source_component: int = 190):
        self.connection_string = connection_string
        self.source_system = source_system
        self.source_component = source_component
        
        self.master = None
        self._running = False
        self._rx_task = None
        self._heartbeat_task = None
        
        # Message callbacks mapping msg_type string -> list of async callbacks
        self._callbacks: Dict[str, List[Callable]] = {}
        
    async def connect(self):
        """Establish the pymavlink connection."""
        logger.info(f"[MAVLink] Connecting to {self.connection_string}...")
        # Create the connection
        self.master = mavutil.mavlink_connection(
            self.connection_string,
            source_system=self.source_system,
            source_component=self.source_component,
            autoreconnect=True
        )
        
        # Wait for a heartbeat from the vehicle to establish link
        logger.info("[MAVLink] Waiting for heartbeat...")
        # Running sync wait_heartbeat in another thread if we don't want to block, 
        # but for simplicity we can poll here using recv_match
        while not self._running:
            msg = self.master.recv_match(type='HEARTBEAT', blocking=False)
            if msg:
                # Update target system/component explicitly just in case
                self.master.target_system = msg.get_srcSystem()
                self.master.target_component = msg.get_srcComponent()
                logger.info(f"[MAVLink] Heartbeat received from system {self.master.target_system} component {self.master.target_component}")
                self._running = True
                break
            await asyncio.sleep(0.5)

        # Request data streams
        if self.master:
            self.master.mav.request_data_stream_send(
                self.master.target_system,
                self.master.target_component,
                mavlink2.MAV_DATA_STREAM_ALL,
                4, # 4 Hz
                1  # Start
            )

        self._rx_task = asyncio.create_task(self._receive_loop())
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        logger.info("[MAVLink] Connected and active.")

    async def close(self):
        """Close connection and background tasks."""
        self._running = False
        if self._rx_task:
            self._rx_task.cancel()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
        if self.master:
            self.master.close()
            self.master = None
        logger.info("[MAVLink] Connection closed.")

    def on_message(self, msg_type: str, callback: Callable):
        """Register a callback for a specific MAVLink message type."""
        if msg_type not in self._callbacks:
            self._callbacks[msg_type] = []
        self._callbacks[msg_type].append(callback)

    async def send(self, msg):
        """Send a MAVLink message (sync wrapped)."""
        if self.master and self._running:
            # pymavlink sending is fast, so synchronous is generally fine
            self.master.mav.send(msg)

    async def _receive_loop(self):
        """Background task to poll for incoming messages and trigger callbacks."""
        while self._running:
            try:
                # Non-blocking poll
                if self.master is None:
                    await asyncio.sleep(0.1)
                    continue

                msg = self.master.recv_match(blocking=False)
                if msg:
                    msg_type = msg.get_type()
                    if msg_type in self._callbacks:
                        for cb in self._callbacks[msg_type]:
                            try:
                                if asyncio.iscoroutinefunction(cb):
                                    await cb(msg)
                                else:
                                    cb(msg)
                            except Exception as e:
                                logger.error(f"[MAVLink] Callback error for {msg_type}: {e}")
                else:
                    await asyncio.sleep(0.01)  # Yield to event loop
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[MAVLink] Receive loop error: {e}")
                await asyncio.sleep(1.0)

    async def _heartbeat_loop(self, interval: float = 1.0):
        """Send periodic heartbeats to maintain link."""
        while self._running:
            try:
                if self.master:
                    self.master.mav.heartbeat_send(
                        mavlink2.MAV_TYPE_GCS,
                        mavlink2.MAV_AUTOPILOT_INVALID,
                        0, 0, 0
                    )
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[MAVLink] Heartbeat error: {e}")
            await asyncio.sleep(interval)

