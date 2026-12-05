import pytest
import networkx as nx
from src.risk_engine.dynamic_risk import DynamicRiskEngine
from src.mavlink_bridge.telemetry import TelemetryState

@pytest.fixture
def sample_graph():
    G = nx.MultiDiGraph()
    G.add_node(1, x=-122.0, y=37.0)
    G.add_node(2, x=-122.1, y=37.1)
    G.add_edge(1, 2, length=100.0, highway="primary")
    return G

def test_telemetry_risk_scaling(sample_graph):
    engine = DynamicRiskEngine(sample_graph)
    
    # Check base weight
    base_weight = sample_graph[1][2][0]["weight"]
    
    # Mock telemetry with low battery
    telemetry = TelemetryState()
    telemetry.battery_remaining = 15 # < 20%
    telemetry.flight_mode = "AUTO"
    
    updated_edges = engine.update_from_telemetry(telemetry)
    assert updated_edges == 1
    
    # New weight should be 2.0x
    new_weight = sample_graph[1][2][0]["weight"]
    assert new_weight == pytest.approx(base_weight * 2.0)
    
    # Mock RTL
    telemetry.flight_mode = "RTL"
    engine.update_from_telemetry(telemetry)
    rtl_weight = sample_graph[1][2][0]["weight"]
    # 2.0x from battery * 0.5x from RTL = 1.0x (back to base weight)
    assert rtl_weight == pytest.approx(base_weight)
    
