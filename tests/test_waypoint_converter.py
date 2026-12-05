import pytest
import networkx as nx
from src.waypoint_converter.converter import WaypointConverter
from src.waypoint_converter.mission_file_io import MissionFileIO
from src.risk_engine.dynamic_risk import DynamicRiskEngine
from pymavlink.dialects.v20 import ardupilotmega as mavlink2
import os

@pytest.fixture
def sample_graph():
    G = nx.MultiDiGraph()
    G.add_node(1, x=-122.0, y=37.0)
    G.add_node(2, x=-122.1, y=37.1)
    G.add_node(3, x=-122.2, y=37.2)
    G.add_edge(1, 2)
    G.add_edge(2, 3)
    return G

def test_path_to_mission_items(sample_graph):
    converter = WaypointConverter(default_alt_m=50.0, default_speed_mps=15.0)
    path = [1, 2, 3]
    
    items = converter.path_to_mission_items(sample_graph, path)
    
    # sequence 0 (home), 1 (speed), 2 (WP1), 3 (WP2), 4 (WP3), 5 (RTL) = 6 items
    assert len(items) == 6
    
    # Home WP
    assert items[0].seq == 0
    assert items[0].command == mavlink2.MAV_CMD_NAV_WAYPOINT
    
    # Speed Change
    assert items[1].seq == 1
    assert items[1].command == mavlink2.MAV_CMD_DO_CHANGE_SPEED
    assert items[1].param2 == 15.0
    
    # WP 2 (Node 2)
    assert items[3].seq == 3
    assert items[3].command == mavlink2.MAV_CMD_NAV_WAYPOINT
    assert items[3].x == int(37.1 * 1e7)
    assert items[3].y == int(-122.1 * 1e7)
    assert items[3].z == 50.0
    
    # RTL
    assert items[-1].command == mavlink2.MAV_CMD_NAV_RETURN_TO_LAUNCH

def test_obstacles_to_geofence(sample_graph):
    converter = WaypointConverter()
    risk_engine = DynamicRiskEngine(sample_graph)
    
    risk_engine.add_obstacle(lat=37.05, lon=-122.05, radius_m=200.0)
    
    items = converter.obstacles_to_geofence_items(risk_engine, start_seq=0)
    assert len(items) == 1
    assert items[0].command == mavlink2.MAV_CMD_NAV_FENCE_CIRCLE_EXCLUSION
    # Radius roughly matching
    assert abs(items[0].param1 - 200.0) < 5.0
    assert items[0].x == int(37.05 * 1e7)

def test_mission_file_io(tmp_path, sample_graph):
    converter = WaypointConverter()
    items = converter.path_to_mission_items(sample_graph, [1, 2, 3])
    
    file_path = tmp_path / "test.waypoints"
    
    MissionFileIO.save_waypoints(items, str(file_path))
    assert os.path.exists(file_path)
    
    loaded_items = MissionFileIO.load_waypoints(str(file_path))
    assert len(loaded_items) == len(items)
    
    for i in range(len(items)):
        assert loaded_items[i].command == items[i].command
        assert loaded_items[i].x == items[i].x
        assert loaded_items[i].y == items[i].y
        assert loaded_items[i].z == items[i].z
