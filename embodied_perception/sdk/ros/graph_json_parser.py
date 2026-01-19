import json
import numpy as np

from embodied_perception.common.utils.colored_logger import ColoredLogger


class GraphJsonParser(object):
    def __init__(self, object_level_name: str, view_level_name: str, room_level_name: str, floor_level_name: str):
        self.object_level_name = object_level_name
        self.view_level_name = view_level_name
        self.room_level_name = room_level_name
        self.floor_level_name = floor_level_name

        self.graph_dict = {
            self.object_level_name: {},
            self.view_level_name: {},
            self.room_level_name: {},
            self.floor_level_name: {},
        }
        """Initialize the JSON loader with logger"""
        self.logger = ColoredLogger.get_logger(__name__)

    def _calc_objects_center_in_place(self, object_nodes):
        """
        Calculate center positions for all object nodes based on their bbox3d
        """
        for node_id, node in object_nodes.items():
            if not isinstance(node, dict):
                self.logger.warning(f"Node {node_id} is not a dictionary")
                continue

            if 'position' in node and node['position']:
                continue

            if 'bbox3d' not in node or node['bbox3d'] is None:
                self.logger.warning(f"Node {node_id} has no bbox3d")
                continue

            try:
                # Calculate center position from bbox3d
                if "full" in node['bbox3d']:
                    self.logger.check(len(node['bbox3d']["full"]) == 8,
                                      f"Node {node_id} has incorrect bbox3d full length")
                    points = node['bbox3d']["full"]
                    points_array = np.array(points)
                    center = np.mean(points_array, axis=0)
                    x_center, y_center, z_center = center[0], center[1], center[2]
                elif "min" in node['bbox3d'] and "max" in node['bbox3d']:
                    # Extract min and max coordinates
                    min_coords = np.array(node['bbox3d']["min"])
                    max_coords = np.array(node['bbox3d']["max"])
                    # Calculate center coordinates
                    center = (min_coords + max_coords) / 2
                    x_center, y_center, z_center = center[0], center[1], center[2]
                else:
                    self.logger.warning(f"Node {node_id} has invalid bbox3d format")
                    continue

                # Update position in the node
                node['position'] = (x_center, y_center, z_center)

            except (KeyError, TypeError) as e:
                self.logger.error(f"Failed to calculate center for node {node_id}: {str(e)}")
                continue

    def __call__(self, graph_json, print_log: bool = False):
        """Parse graph data and categorize nodes by their types.

        Args:
            graph_json: Input graph data, can be either list or dict of nodes, or a JSON string
        """
        self.logger.info("Start parsing graph")

        # Clear previous data
        for item in self.graph_dict:
            self.graph_dict[item].clear()

        # Check input type and parse if necessary
        if isinstance(graph_json, str):
            try:
                graph_json = json.loads(graph_json)
            except json.JSONDecodeError as e:
                self.logger.error(f"Failed to parse JSON string: {str(e)}")
                return

        # Get nodes from either dict or list input
        nodes = graph_json.values() if isinstance(graph_json, dict) else graph_json

        for node in nodes:
            if not isinstance(node, dict):
                self.logger.warning(f"Node {node} is not a dictionary")
                continue

            node_id = node.get('id')
            level_type = node.get('type')

            if not node_id or not level_type:
                self.logger.warning(f"Node {node} is missing 'id' or 'type'")
                continue

            # Store node in corresponding dictionary
            if level_type in self.graph_dict:
                self.graph_dict[level_type][node_id] = node
            else:
                self.logger.warning(f"Unknown node type '{level_type}' for node {node_id}")

        self._calc_objects_center_in_place(self.graph_dict[self.object_level_name])

        if print_log:
            self.logger.info(f"Parsed nodes: {len(self.graph_dict[self.object_level_name])} objects, "
                             f"{len(self.graph_dict[self.view_level_name])} views, "
                             f"{len(self.graph_dict[self.room_level_name])} rooms, "
                             f"{len(self.graph_dict[self.floor_level_name])} floors")
