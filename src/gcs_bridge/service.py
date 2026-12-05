import asyncio
from fastapi import FastAPI, APIRouter, WebSocket, BackgroundTasks, WebSocketDisconnect
from pydantic import BaseModel
import os
import networkx as nx
from typing import List, Dict, Any, Optional

from src.utils.config import DEFAULT_LOCATION, NETWORK_TYPE
# Assume these are loaded & managed globally or passed via AppState
from src.map_engine.data_loader import DataLoader
from src.risk_engine.dynamic_risk import DynamicRiskEngine
from src.planning.algorithms import PathPlanner
from src.planning.replanner import RealTimeRePlanner
from src.mavlink_bridge.connection import MAVLinkConnection
from src.mavlink_bridge.mission_protocol import MissionProtocol
from src.waypoint_converter.converter import WaypointConverter

app = FastAPI(title="Spectre GCS Bridge")
router = APIRouter()

# Global State (In a real app, use dependency injection / lifespan)
class AppState:
    graph: nx.MultiDiGraph = None
    risk_engine: DynamicRiskEngine = None
    replanner: RealTimeRePlanner = None
    mavlink_conn: MAVLinkConnection = None
    mission_protocol: MissionProtocol = None
    waypoint_converter: WaypointConverter = None
    active_websockets: List[WebSocket] = []

state = AppState()

# -- Models --

class PlanRequest(BaseModel):
    start_lat: float
    start_lon: float
    end_lat: float
    end_lon: float
    altitude_m: float = 50.0

class ReplanRequest(BaseModel):
    add_obstacle_lat: Optional[float] = None
    add_obstacle_lon: Optional[float] = None
    obstacle_radius_m: Optional[float] = None
    risk_multiplier: Optional[float] = None

# -- Lifespan (Mocked here for integration) --

def get_nearest_node(graph, lat, lon):
    import osmnx as ox
    return ox.distance.nearest_nodes(graph, X=lon, Y=lat)

# -- Endpoints --

@app.post("/api/plan")
async def plan_route(req: PlanRequest):
    """Initial route planning from MP plugin."""
    if not state.graph:
        return {"error": "Graph not loaded."}

    start_node = get_nearest_node(state.graph, req.start_lat, req.start_lon)
    end_node = get_nearest_node(state.graph, req.end_lat, req.end_lon)

    planner = PathPlanner(state.graph)
    path, cost = planner.a_star(start_node, end_node)
    
    if not path:
        return {"error": "No path found."}

    # Convert to MAVLink items
    items = state.waypoint_converter.path_to_mission_items(
        state.graph, path, req.altitude_m
    )
    
    # Upload via MAVLink
    if state.mission_protocol:
        asyncio.create_task(state.mission_protocol.upload_mission(items))

    # Convert back to simple dicts for JSON
    json_path = [{"lat": state.graph.nodes[n]['y'], "lon": state.graph.nodes[n]['x']} for n in path]
    return {
        "status": "planned",
        "cost": cost,
        "nodes_count": len(path),
        "path": json_path
    }

@app.post("/api/replan")
async def trigger_replan(req: ReplanRequest):
    """Trigger a re-plan, potentially with a new obstacle."""
    if not state.replanner:
        return {"error": "Replanner not running."}

    idx = None
    if req.add_obstacle_lat and req.add_obstacle_lon:
        idx = state.replanner.add_obstacle_and_replan(
            lat=req.add_obstacle_lat, 
            lon=req.add_obstacle_lon,
            radius_m=req.obstacle_radius_m or 100.0,
            risk_multiplier=req.risk_multiplier or 10.0
        )
    else:
        state.replanner._do_replan()
        
    return {"status": "replan_triggered", "new_obstacle_idx": idx}

@app.websocket("/ws/live")
async def websocket_live_feed(websocket: WebSocket):
    await websocket.accept()
    state.active_websockets.append(websocket)
    try:
        while True:
            # Keep connection open, client can send commands if needed
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        state.active_websockets.remove(websocket)

async def broadcast_replan(path, cost):
    """Callback registered with RealTimeReplanner."""
    json_path = [{"lat": state.graph.nodes[n]['y'], "lon": state.graph.nodes[n]['x']} for n in path]
    msg = {
        "type": "replan_event",
        "cost": cost,
        "path": json_path
    }
    
    # Send to WebSockets
    for ws in state.active_websockets.copy():
        try:
            await ws.send_json(msg)
        except Exception:
            state.active_websockets.remove(ws)
            
    # Also push to MAVLink Auto-upload
    if state.mission_protocol and state.waypoint_converter:
        items = state.waypoint_converter.path_to_mission_items(state.graph, path, 50.0)
        asyncio.create_task(state.mission_protocol.upload_mission(items))

app.include_router(router)
