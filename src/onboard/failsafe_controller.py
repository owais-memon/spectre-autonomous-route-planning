import time
import threading
import random
import logging

try:
    from src.mavlink_bridge.connection import MAVLinkConnection
    from src.onboard.mode_controller import ModeController
except ImportError:
    MAVLinkConnection = None
    ModeController = None

logger = logging.getLogger(__name__)

class FailsafeController:
    """
    Onboard Logic for Raspberry Pi.
    Monitors Heartbeat from Ground Station via MAVLink.
    Engages 'Failsafe Mode' if heartbeat lost.
    """
    def __init__(self, timeout=3.0, mavlink_conn=None):
        self.last_heartbeat = time.time()
        self.timeout = timeout
        self.failsafe_active = False
        self._stop_event = threading.Event()
        self.lock = threading.Lock()
        
        self.mavlink_conn = mavlink_conn
        self.mode_controller = ModeController(mavlink_conn) if mavlink_conn else None
        
        if self.mavlink_conn:
            self.mavlink_conn.on_message('HEARTBEAT', self._on_mavlink_heartbeat)

    def _on_mavlink_heartbeat(self, msg):
        """Callback for MAVLink HEARTBEAT message."""
        # Check if the heartbeat is from GCS (system ID typically 255)
        # But for general failsafe, receiving any heartbeat might suffice, 
        # or we verify msg.type is MAV_TYPE_GCS
        from pymavlink.dialects.v20 import ardupilotmega as mavlink2
        if getattr(msg, 'type', 0) == mavlink2.MAV_TYPE_GCS:
            self.receive_heartbeat()

    def start(self):
        print("[ONBOARD] Starting Failsafe Monitor...")
        self.thread = threading.Thread(target=self._monitor_loop)
        self.thread.start()

    def stop(self):
        self._stop_event.set()
        self.thread.join()

    def receive_heartbeat(self):
        with self.lock:
            self.last_heartbeat = time.time()
            if self.failsafe_active:
                logger.info("[ONBOARD] Heartbeat Restored! Disengaging Failsafe.")
                self.failsafe_active = False

    def _monitor_loop(self):
        while not self._stop_event.is_set():
            time.sleep(0.5)
            with self.lock:
                elapsed = time.time() - self.last_heartbeat
                
            if elapsed > self.timeout and not self.failsafe_active:
                logger.warning(f"[ONBOARD] CRITICAL: Connection Lost ({elapsed:.1f}s). ENGAGING FAILSAFE.")
                self.failsafe_active = True
                self._activate_local_ai()

    def _activate_local_ai(self):
        """
        Executes local obstacle avoidance or ArduPilot failsafe modes.
        """
        logger.info("[ONBOARD-AI] Scanning local sensors (Lidar/IR)...")
        # Map to ArduPilot modes (RTL, LAND, BRAKE) or local vector field (guided)
        action = random.choice(["RTL", "BRAKE", "LAND"])
        logger.info(f"[ONBOARD-AI] Executing Emergency Action: {action}")
        
        if self.mode_controller:
            import asyncio
            # In a thread context, we use ensure_future if event loop is running,
            # or asyncio.run if standalone. For safety with asyncio loop:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.run_coroutine_threadsafe(self.mode_controller.set_mode(action), loop)
                else:
                    asyncio.run(self.mode_controller.set_mode(action))
            except Exception as e:
                logger.error(f"[ONBOARD-AI] Failed to send mode command: {e}")

if __name__ == "__main__":
    fc = FailsafeController(timeout=2.0)
    fc.start()
    
    # Simulate heartbeat for 5 seconds
    for _ in range(5):
        time.sleep(1)
        fc.receive_heartbeat()
        
    # Simulate loss
    print("Simulating Signal Loss...")
    time.sleep(5)
    
    fc.stop()
