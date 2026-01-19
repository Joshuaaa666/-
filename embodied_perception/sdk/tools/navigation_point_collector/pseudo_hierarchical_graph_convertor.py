# Copyright 2025 Tencent. All rights reserved.
import os
from typing import Dict, Any, List
import numpy as np

from embodied_perception.common.utils.json_loader import JsonLoader
from embodied_perception.common.utils.json_saver import JsonSaver
from embodied_perception.common.utils.colored_logger import ColoredLogger


class PseudoHierarchicalGraphConvertor:
    """Converts navigation points data to RoomNode format"""

    def __init__(self, input_file):
        """
        Initialize the convertor

        Args:
            input_file: Path to navigation_points.json file
        """
        self.input_file = input_file
        self.json_loader = JsonLoader()
        self.json_saver = JsonSaver()

        # Unit: m
        self.fixed_room_node_height = 3.0
        self.logger = ColoredLogger.get_logger(__name__)
        self._validate_file()

    def _validate_file(self) -> bool:
        """
        Validate if JSON file exists and has correct format

        Returns:
            bool: Whether file is valid
        """
        try:
            self.json_loader.load(self.input_file)
            return True
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"File validation failed: {e}")
            return False

    def load_navigation_points(self) -> Dict[str, Any]:
        """Load navigation points from JSON file"""
        if not os.path.exists(self.input_file):
            raise FileNotFoundError(f"Navigation points file not found: {self.input_file}")

        return self.json_loader.load(self.input_file)

    def calculate_position(self, navigation_points: List[Dict[str, List[float]]]) -> List[float]:
        """Calculate average position from navigation points"""
        if not navigation_points:
            return [0.0, 0.0, 0.0]

        positions = [point['position'] for point in navigation_points]
        avg_position = np.mean(positions, axis=0).tolist()
        # Fixed the z component to the predefined height
        avg_position[2] = self.fixed_room_node_height
        return avg_position

    def calculate_bbox3d(self, navigation_points: List[Dict[str, List[float]]]) -> Dict[str, Any]:
        """Calculate 3D bounding box from navigation points"""
        if not navigation_points:
            return None

        positions = [point['position'] for point in navigation_points]
        positions_array = np.array(positions)

        min_coords = positions_array.min(axis=0).tolist()
        max_coords = positions_array.max(axis=0).tolist()

        # Add some padding to the bounding box
        padding = 1.0
        min_coords = [min_coords[0] - padding, min_coords[1] - padding, min_coords[2] - padding]
        max_coords = [max_coords[0] + padding, max_coords[1] + padding, max_coords[2] + padding]

        # Generate 8 corner points for full format
        full_points = []
        for x in [min_coords[0], max_coords[0]]:
            for y in [min_coords[1], max_coords[1]]:
                for z in [min_coords[2], max_coords[2]]:
                    full_points.append([x, y, z])

        return {
            'min': min_coords,
            'max': max_coords,
            'full': full_points
        }

    def convert_to_room_node_format(self, scene_name: str, scene_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert scene data to RoomNode format

        Args:
            scene_name: Name of the scene/room
            scene_data: Original scene data with pose and navigation_point

        Returns:
            Dict in RoomNode format
        """
        navigation_points = scene_data.get('navigation_point', [])

        # Calculate position as average of navigation points
        position = self.calculate_position(navigation_points)

        # Calculate 3D bounding box
        bbox3d = self.calculate_bbox3d(navigation_points)

        # Create RoomNode format dictionary
        room_node = {
            "id": scene_name,
            "type": "room",
            "timestamp": None,
            "label": scene_name,
            "position": position,
            "bbox3d": bbox3d,
            "caption": f"Room: {scene_name}",
            "navigation_points": navigation_points,
            "parent": [],
            "child": [],
            "relations": {}
        }

        return room_node

    def convert_all_scenes(self) -> List[Dict[str, Any]]:
        """Convert all scenes to RoomNode format"""
        navigation_data = self.load_navigation_points()
        room_nodes = []

        for scene_name, scene_data in navigation_data.items():
            room_node = self.convert_to_room_node_format(scene_name, scene_data)
            room_nodes.append(room_node)

        return room_nodes

    def save_room_nodes(self, room_nodes: List[Dict[str, Any]],
                        output_file: str):
        """Save room nodes to JSON file"""
        self.json_saver.save(json_data=room_nodes, file_name=output_file, compact_mode=True)

    def get_room_node_dict(self, scene_name: str) -> Dict[str, Any]:
        """
        Get a single RoomNode dictionary for specified scene

        Args:
            scene_name: Name of the scene to convert

        Returns:
            Dict in RoomNode format for the specified scene
        """
        navigation_data = self.load_navigation_points()

        if scene_name not in navigation_data:
            raise KeyError(f"Scene '{scene_name}' not found in navigation points")

        scene_data = navigation_data[scene_name]
        return self.convert_to_room_node_format(scene_name, scene_data)


def main():
    """Main function for testing"""
    # Must provide file path
    file_path = os.path.join(
        os.path.dirname(__file__),
        "data",
        "navigation_points.json"
    )
    convertor = PseudoHierarchicalGraphConvertor(file_path)

    # Convert all scenes
    room_nodes = convertor.convert_all_scenes()

    # Save to file
    output_file = "tools/navigation_point_collector/data/navigation_points_graph.json"
    convertor.save_room_nodes(room_nodes=room_nodes, output_file=output_file)


if __name__ == "__main__":
    main()
