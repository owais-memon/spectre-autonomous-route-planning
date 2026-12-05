import time
import logging
import threading
from src.mavlink_bridge.telemetry import TelemetryListener
from src.risk_engine.dynamic_risk import DynamicRiskEngine

logger = logging.getLogger(__name__)

class TelemetryFeeder:
    """
    Feeds live telemetry from MAVLink into the Dynamic Risk Engine.
    """
    def __init__(self, listener: TelemetryListener, risk_engine: DynamicRiskEngine, update_interval: float = 2.0):
        self.listener = listener
        self.risk_engine = risk_engine
        self.update_interval = update_interval
        self._running = False
        self._thread = None

    def start(self):
        if self._running: return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("[TelemetryFeeder] Started feeding telemetry to risk engine.")

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=self.update_interval + 1)
        logger.info("[TelemetryFeeder] Stopped.")

    def _loop(self):
        while self._running:
            state = self.listener.get_state()
            self.risk_engine.update_from_telemetry(state)
            time.sleep(self.update_interval)

if __name__ == "__main__":
    pass
