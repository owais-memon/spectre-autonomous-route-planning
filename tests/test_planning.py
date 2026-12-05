"""
test_planning.py - Unit tests for the Route Planning algorithms.
"""
import pytest
import networkx as nx
import math
from src.planning.algorithms import PathPlanner

@pytest.fixture
def synthetic_graph():
    """
    Creates a simple synthetic graph for testing.
    Structure:
    A(0,0) --1--> B(1,0) --1--> C(2,0)
    |             |
    1             1
    |             |
    D(0,1) --1--> E(1,1)
    
    Weights are simple integers for 'weight', but we also need lat/lon ('x', 'y') for A* heuristic.
    Let's assume a Euclidean plane where x,y are degrees (unrealistic but fine for math check).
    """
    G = nx.DiGraph()
    
    # Add nodes with coordinates (x=lon, y=lat)
    G.add_node('A', x=0.0, y=0.0)
    G.add_node('B', x=1.0, y=0.0)
    G.add_node('C', x=2.0, y=0.0)
    G.add_node('D', x=0.0, y=1.0)
    G.add_node('E', x=1.0, y=1.0)
    
    # Add edges with weights
    G.add_edge('A', 'B', weight=1.0)
    G.add_edge('B', 'C', weight=1.0)
    G.add_edge('A', 'D', weight=1.0)
    G.add_edge('D', 'E', weight=1.0)
    G.add_edge('B', 'E', weight=1.0) # Diagonal-ish shortcut in topology
    
    return G

def test_dijkstra_simple(synthetic_graph):
    planner = PathPlanner(synthetic_graph)
    path, cost = planner.dijkstra('A', 'E')
    
    # Two paths: A->B->E (cost 2) and A->D->E (cost 2)
    assert cost == 2.0
    assert path in [['A', 'B', 'E'], ['A', 'D', 'E']]
    print(f"Dijkstra path: {path}, Cost: {cost}")

def test_a_star_heuristic(synthetic_graph):
    planner = PathPlanner(synthetic_graph)
    path, cost = planner.a_star('A', 'C')
    
    assert cost == 2.0
    assert path == ['A', 'B', 'C']
    print(f"A* path: {path}, Cost: {cost}")

def test_no_path(synthetic_graph):
    synthetic_graph.add_node('Z', x=10.0, y=10.0)
    # Z is disconnected
    
    planner = PathPlanner(synthetic_graph)
    path, cost = planner.a_star('A', 'Z')
    
    assert path is None
    assert cost == float('inf')
