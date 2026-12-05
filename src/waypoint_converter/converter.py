import logging
from typing import List, Tuple, Any
import networkx as nx
from pymavlink.dialects.v20 import ardupilotmega as mavlink2

logger = logging.getLogger(__name__)

class WaypointConverter:
    """
    Converts OSMnx graph paths and risk obstacles to MAVLink mission format.
    """
    def __init__(self, default_alt_m: float = 50.0, default_speed_mps: float = 10.0):
        self.default_alt_m = default_alt_m
        self.default_speed_mps = default_speed_mps

    def path_to_mission_items(self, graph: nx.MultiDiGraph, path: List[int], altitude_m: float = None) -> List[mavlink2.MAVLink_mission_item_int_message]:
        """
        Converts a sequence of node IDs to MAVLink_mission_item_int_message.
        """
        if not path:
            return []

        alt = altitude_m if altitude_m is not None else self.default_alt_m
        items = []

        # Sequence 0 is always the home waypoint. 
        # In this implementation, we just use the first point as home/dummy
        
        home_node = graph.nodes[path[0]]
        home_lat_int = int(round(home_node['y'] * 1e7))
        home_lon_int = int(round(home_node['x'] * 1e7))
        
        # MAV_CMD_NAV_WAYPOINT for home (sequence 0)
        item0 = mavlink2.MAVLink_mission_item_int_message(
            0, # target_system
            0, # target_component
            0, # seq
            mavlink2.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
            mavlink2.MAV_CMD_NAV_WAYPOINT,
            0, # current
            1, # autocontinue
            0, 0, 0, 0, # params 1-4 (hold_time, accept_radius, pass_radius, yaw)
            home_lat_int, home_lon_int, 0.0 # x, y, z (alt is 0 for home relative)
        )
        items.append(item0)

        seq = 1
        # Add DO_CHANGE_SPEED
        speed_item = mavlink2.MAVLink_mission_item_int_message(
            0, 0, seq,
            mavlink2.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
            mavlink2.MAV_CMD_DO_CHANGE_SPEED,
            0, 1,
            # param1=speed_type (1=Ground, 0=Air), param2=speed, param3=throttle, param4=0
            1, self.default_speed_mps, -1, 0,
            0, 0, 0.0
        )
        items.append(speed_item)
        seq += 1

        for i, node_id in enumerate(path):
            node = graph.nodes[node_id]
            lat_int = int(round(node['y'] * 1e7))
            lon_int = int(round(node['x'] * 1e7))

            item = mavlink2.MAVLink_mission_item_int_message(
                0, 0, seq,
                mavlink2.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
                mavlink2.MAV_CMD_NAV_WAYPOINT,
                0, 1,
                0, 0, 0, 0, # wait params
                lat_int, lon_int, alt
            )
            items.append(item)
            seq += 1

        # Add RTL at the end
        rtl_item = mavlink2.MAVLink_mission_item_int_message(
            0, 0, seq,
            mavlink2.MAV_FRAME_MISSION,
            mavlink2.MAV_CMD_NAV_RETURN_TO_LAUNCH,
            0, 1,
            0, 0, 0, 0,
            0, 0, 0.0
        )
        items.append(rtl_item)

        return items

    def obstacles_to_geofence_items(self, risk_engine: Any, start_seq: int = 0) -> List[mavlink2.MAVLink_mission_item_int_message]:
        """
        Converts active obstacles to MAVLink polygon inclusion/exclusion items.
        Returns a list of mission items (geofence).
        """
        items = []
        seq = start_seq
        
        # We need to approximate a circle polygon for each obstacle
        import math
        
        for geom, mult in risk_engine._obstacles:
            if geom is None:
                continue
            
            # Simplified approach: If it's a circle, we could do polygon inclusion/exclusion,
            # or just use MAV_CMD_NAV_FENCE_CIRCLE_EXCLUSION.
            # MAV_CMD_NAV_FENCE_CIRCLE_EXCLUSION is param1=radius, x=lat, y=lon
            
            # shapely geometry centroid as center
            centroid = geom.centroid
            lat_int = int(round(centroid.y * 1e7))
            lon_int = int(round(centroid.x * 1e7))
            
            # calculate approx radius in meters from the geometry bounds
            minx, miny, maxx, maxy = geom.bounds
            # roughly dist in deg * 111139.0
            radius_m = (maxx - minx) / 2.0 * 111139.0
            
            item = mavlink2.MAVLink_mission_item_int_message(
                0, 0, seq,
                mavlink2.MAV_FRAME_GLOBAL_INT,
                mavlink2.MAV_CMD_NAV_FENCE_CIRCLE_EXCLUSION,
                0, 1,
                radius_m, 0, 0, 0, # param1 is radius
                lat_int, lon_int, 0.0
            )
            items.append(item)
            seq += 1

        return items
