from typing import List
import logging
from pymavlink.dialects.v20 import ardupilotmega as mavlink2

logger = logging.getLogger(__name__)

class MissionFileIO:
    """
    Saves and loads MAVLink mission items to standard .waypoints file format.
    Compatible with Mission Planner and QGroundControl.
    """
    
    @staticmethod
    def save_waypoints(items: List[mavlink2.MAVLink_mission_item_int_message], filename: str):
        """
        Save mission items to Mission Planner / QGC .waypoints text format.
        Format: QGC WPL <VERSION>
        <INDEX> <CURRENT_WP> <COORD_FRAME> <COMMAND> <PARAM1> <PARAM2> <PARAM3> <PARAM4> <PARAM5/X/LAT> <PARAM6/Y/LON> <PARAM7/Z/ALT> <AUTOCONTINUE>
        """
        try:
            with open(filename, 'w') as f:
                f.write("QGC WPL 110\n")
                
                for i, item in enumerate(items):
                    lat = item.x / 1e7 if item.x != 0 else 0.0
                    lon = item.y / 1e7 if item.y != 0 else 0.0
                    alt = item.z
                    
                    line = f"{i}\t{item.current}\t{item.frame}\t{item.command}\t{item.param1}\t{item.param2}\t{item.param3}\t{item.param4}\t{lat}\t{lon}\t{alt}\t{item.autocontinue}\n"
                    f.write(line)
            logger.info(f"Saved {len(items)} waypoints to {filename}")
        except Exception as e:
            logger.error(f"Error saving waypoints: {e}")

    @staticmethod
    def load_waypoints(filename: str) -> List[mavlink2.MAVLink_mission_item_int_message]:
        """
        Load mission items from .waypoints file.
        """
        items = []
        try:
            with open(filename, 'r') as f:
                lines = f.readlines()
                if not lines or not lines[0].startswith("QGC WPL"):
                    raise ValueError("Invalid waypoint file format")
                    
                for line in lines[1:]:
                    parts = line.strip().split()
                    if len(parts) >= 12:
                        seq = int(parts[0])
                        current = int(parts[1])
                        frame = int(parts[2])
                        command = int(parts[3])
                        p1 = float(parts[4])
                        p2 = float(parts[5])
                        p3 = float(parts[6])
                        p4 = float(parts[7])
                        lat = float(parts[8])
                        lon = float(parts[9])
                        alt = float(parts[10])
                        autocontinue = int(parts[11])
                        
                        lat_int = int(lat * 1e7)
                        lon_int = int(lon * 1e7)
                        
                        item = mavlink2.MAVLink_mission_item_int_message(
                            0, 0, seq,
                            frame, command,
                            current, autocontinue,
                            p1, p2, p3, p4,
                            lat_int, lon_int, alt
                        )
                        items.append(item)
            logger.info(f"Loaded {len(items)} waypoints from {filename}")
        except Exception as e:
            logger.error(f"Error loading waypoints: {e}")
        return items
