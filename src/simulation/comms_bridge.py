import time
import random
import threading

class CommsBridge:
    """
    Simulates the radio link between Ground Station and Spectre Drone.
    Handles Telemetry (Uplink) and Commands (Downlink).
    Simulates Signal Loss.
    """
    def __init__(self, failure_rate=0.0):
        self.connected = True
        self.failure_rate = failure_rate
        self.telemetry_buffer = {}
        self.command_buffer = []
        self._stop_event = threading.Event()
        self.lock = threading.Lock()

    def start(self):
        """Starts the background thread for link simulation."""
        self.thread = threading.Thread(target=self._link_loop)
        self.thread.start()

    def stop(self):
        self._stop_event.set()
        self.thread.join()

    def _link_loop(self):
        while not self._stop_event.is_set():
            time.sleep(1)
            # Simulate random connection drop
            if random.random() < self.failure_rate:
                with self.lock:
                    self.connected = False
                    print("[COMMS] Connection LOST!")
            else:
                with self.lock:
                    if not self.connected:
                        print("[COMMS] Connection RESTORED.")
                    self.connected = True

    def send_command(self, command):
        """Send command to Drone (Downlink)"""
        if not self.connected:
            print("[COMMS] Failed to send command: Link Down.")
            return False
        
        with self.lock:
            self.command_buffer.append(command)
            # print(f"[COMMS] Sent command: {command['type']}")
        return True

    def get_telemetry(self):
        """Simulate receiving telemetry from Drone (Uplink)"""
        if not self.connected:
            return None
        
        # Simulated Telemetry
        return {
            "lat": 37.7749 + random.uniform(-0.001, 0.001),
            "lon": -122.4194 + random.uniform(-0.001, 0.001),
            "battery": 85.0,
            "status": "ARMED"
        }

    def is_connected(self):
        with self.lock:
            return self.connected
