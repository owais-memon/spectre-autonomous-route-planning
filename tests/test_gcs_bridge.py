import pytest
from fastapi.testclient import TestClient
from src.gcs_bridge.service import app, state, PlanRequest, ReplanRequest
import networkx as nx

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_state():
    # Setup mock graph
    G = nx.MultiDiGraph()
    G.add_node(1, x=-122.0, y=37.0)
    G.add_node(2, x=-122.1, y=37.1)
    G.add_node(3, x=-122.2, y=37.2)
    G.add_edge(1, 2, weight=1.0)
    G.add_edge(2, 3, weight=1.0)
    
    state.graph = G
    
    # Mock waypointer converter
    class MockConverter:
        def path_to_mission_items(self, graph, path, altitude_m):
            return []
    state.waypoint_converter = MockConverter()
    
    state.mission_protocol = None
    
    yield
    
    # Teardown
    state.graph = None

def test_plan_route():
    # Mock get_nearest_node locally to avoid OSMnx dependency in pure unit test
    def mock_get_nearest_node(graph, lat, lon):
        if lat == 37.0: return 1
        return 3
    
    import src.gcs_bridge.service
    src.gcs_bridge.service.get_nearest_node = mock_get_nearest_node
    
    response = client.post("/api/plan", json={
        "start_lat": 37.0,
        "start_lon": -122.0,
        "end_lat": 37.2,
        "end_lon": -122.2,
        "altitude_m": 50.0
    })
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "planned"
    assert data["nodes_count"] == 3
    assert len(data["path"]) == 3
    
def test_replan_route():
    class MockReplanner:
        def add_obstacle_and_replan(self, lat, lon, radius_m, risk_multiplier):
            return 1
        def _do_replan(self):
            pass
            
    state.replanner = MockReplanner()
    
    # Test with new obstacle
    response = client.post("/api/replan", json={
        "add_obstacle_lat": 37.05,
        "add_obstacle_lon": -122.05,
        "obstacle_radius_m": 150.0
    })
    
    assert response.status_code == 200
    assert response.json()["status"] == "replan_triggered"
    assert response.json()["new_obstacle_idx"] == 1
    
    # Test without new obstacle
    response = client.post("/api/replan", json={})
    assert response.status_code == 200
    assert response.json()["status"] == "replan_triggered"
    assert response.json()["new_obstacle_idx"] is None
