# Copyright 2025 Tencent. All rights reserved.
import os
from typing import Any, Optional
import numpy as np
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.ros.ros_bridge import RosBridge

# ROS version
IS_ROS2 = int(os.environ.get("ROS_VERSION", 1)) == 2
# fmt: off
from visualization_msgs.msg import Marker, MarkerArray
from std_msgs.msg import ColorRGBA
from geometry_msgs.msg import Point, Quaternion
# fmt: on


class CubeWireframe:
    """
    A class to visualize 3D cubes as wireframes in RViz
    Implement the corresponding Python version functionality in the form of `slam/rviz/cube_wireframe.cc`

    Attributes:
        base_frame_id (str): Reference frame for visualization
        color (ColorRGBA): Color of the wireframe
        line_width (float): Width of the wireframe lines
        marker_array (MarkerArray): ROS message containing all markers
    """

    NUM_VERTICES = 8
    NUM_EDGES = 12

    # Define edges connecting cube vertices
    EDGES = [
        (6, 7), (7, 5), (5, 4), (4, 6),  # Ceiling edges
        (2, 3), (3, 1), (1, 0), (0, 2),  # Floor edges
        (6, 2), (0, 4), (5, 1), (3, 7)   # Vertical edges
    ]

    def __init__(self, base_frame_id: str, color: ColorRGBA = None,
                 line_width: float = 0.01, node: Optional[Any] = None):
        """
        Initialize the cube wireframe visualizer

        Args:
            base_frame_id: Reference frame for visualization
            color: Color of the wireframe
            line_width: Width of the wireframe lines
        """
        self.base_frame_id = base_frame_id
        self.color = color or self._create_color(1.0, 0.0, 0.0, 1.0)
        self.default_colors = [self.color for _ in range(2 * self.NUM_EDGES)]
        self.line_width = line_width
        self.marker_array = MarkerArray()
        self.node = node
        self.logger = ColoredLogger.get_logger(__name__)

    def update_color_and_linewidth(self, color: ColorRGBA = None, line_width: float = None):
        self.color = color if color is not None else self.color
        self.line_width = line_width if line_width is not None else self.line_width

    def _create_color(self, r, g, b, a):
        if IS_ROS2:
            return ColorRGBA(r=float(r), g=float(g), b=float(b), a=float(a))
        else:
            return ColorRGBA(float(r), float(g), float(b), float(a))

    def _create_point(self, x, y, z):
        x_float = float(x) if x is not None else 0.0
        y_float = float(y) if y is not None else 0.0
        z_float = float(z) if z is not None else 0.0

        if IS_ROS2:
            return Point(x=x_float, y=y_float, z=z_float)
        else:
            return Point(x_float, y_float, z_float)

    def _create_quaternion(self, x, y, z, w):
        x_float = float(x) if x is not None else 0.0
        y_float = float(y) if y is not None else 0.0
        z_float = float(z) if z is not None else 0.0
        w_float = float(w) if w is not None else 1.0

        if IS_ROS2:
            return Quaternion(x=x_float, y=y_float, z=z_float, w=w_float)
        else:
            return Quaternion(x_float, y_float, z_float, w_float)

    def _initialize_marker(self, marker_id: int) -> Marker:
        """
        Create and initialize a new marker

        Args:
            marker_id: Unique ID for the marker

        Returns:
            Initialized Marker object
        """
        marker = Marker()
        marker.header.frame_id = self.base_frame_id
        marker.header.stamp = RosBridge.get_time(self.node)
        marker.id = marker_id
        marker.type = Marker.LINE_STRIP
        marker.action = Marker.ADD
        marker.scale.x = self.line_width

        # Initialize points with version-compatible method
        marker.points = [self._create_point(0, 0, 0) for _ in range(2 * self.NUM_EDGES)]
        marker.colors = [self.color for _ in range(2 * self.NUM_EDGES)]
        marker.pose.orientation = self._create_quaternion(0, 0, 0, 1)
        return marker

    def _reset_markers(self, markers):
        """
        Reset all markers in the marker array to their initial state
        """
        for marker in markers:
            marker.points = [self._create_point(0, 0, 0) for _ in range(2 * self.NUM_EDGES)]
            marker.colors = [self.color for _ in range(2 * self.NUM_EDGES)]
            marker.scale.x = self.line_width
            marker.action = Marker.ADD

    def _update_marker_array(self, extents_len):
        # Resize markers array to match extents length
        current_len = len(self.marker_array.markers)
        target_len = extents_len
        # Remove extra markers if needed (more efficient than multiple pops)
        if current_len > target_len:
            self.marker_array.markers = self.marker_array.markers[:target_len]

        # Add new markers incrementally
        self._reset_markers(self.marker_array.markers)
        # Add new markers if needed
        if target_len > current_len:
            for i in range(current_len, target_len):
                new_marker = self._initialize_marker(i)
                self.marker_array.markers.append(new_marker)

    def update(self, extents, ros_timestamp=None, node_id_with_color_forcube_wireframe=None):
        """
        Update the visualization with new cube extents

        Args:
            extents: Dictionary mapping node IDs to cube extent definitions. Each value can be:
                    - A dict with 'full' key containing list of 8 vertices (each as numpy array)
                    - A dict with 'min' and 'max' keys defining AlignedBox3d-like bounds
                    Example formats:
                        {'node1': {'full': [np.array(...), ...]}}  # 8 vertices
                        {'node2': {'min': [x,y,z], 'max': [x,y,z]}}  # bounding box
        """
        if not extents:
            return

        self._update_marker_array(len(extents))

        for idx, (node_id, extent) in enumerate(extents.items()):
            # Distinguish the colors of different IDs under highlight mode
            if node_id_with_color_forcube_wireframe is not None and node_id_with_color_forcube_wireframe:
                if node_id in node_id_with_color_forcube_wireframe.keys():
                    self.marker_array.markers[idx].colors = [
                        node_id_with_color_forcube_wireframe[node_id] for _ in range(2 * self.NUM_EDGES)]
                else:
                    self.logger.warning(f"Node ID {node_id} not found in node_id_with_color_forcube_wireframe")

            # Get vertices from AlignedBox3d-like format
            if isinstance(extent, dict) and 'full' in extent:
                pt_list = extent['full']
                vertices = np.array([
                    pt_list[1],  # 0: bottom-left-floor
                    pt_list[7],  # 1: bottom-right-floor
                    pt_list[0],  # 2: top-left-floor
                    pt_list[2],  # 3: top-right-floor
                    pt_list[6],  # 4: bottom-left-ceil
                    pt_list[4],  # 5: bottom-right-ceil
                    pt_list[3],  # 6: top-left-ceil
                    pt_list[5]   # 7: top-right-ceil
                ])
            elif isinstance(extent, dict) and 'min' in extent and 'max' in extent:
                min_pt = np.array(extent['min'])
                max_pt = np.array(extent['max'])
                vertices = np.array([
                    [min_pt[0], min_pt[1], min_pt[2]],   # 0: bottom-left-floor
                    [max_pt[0], min_pt[1], min_pt[2]],   # 1: bottom-right-floor
                    [min_pt[0], max_pt[1], min_pt[2]],   # 2: top-left-floor
                    [max_pt[0], max_pt[1], min_pt[2]],   # 3: top-right-floor
                    [min_pt[0], min_pt[1], max_pt[2]],   # 4: bottom-left-ceil
                    [max_pt[0], min_pt[1], max_pt[2]],   # 5: bottom-right-ceil
                    [min_pt[0], max_pt[1], max_pt[2]],   # 6: top-left-ceil
                    [max_pt[0], max_pt[1], max_pt[2]]    # 7: top-right-ceil
                ])
            else:
                self.logger.error("The extent must be a dictionary containing the fields min, max or full")
                exit(1)

            # Update marker points
            marker = self.marker_array.markers[idx]
            if ros_timestamp is not None:
                marker.header.stamp = ros_timestamp

            point_idx = 0
            for from_idx, to_idx in self.EDGES:
                marker.points[point_idx] = self._create_point(
                    vertices[from_idx][0],
                    vertices[from_idx][1],
                    vertices[from_idx][2]
                )
                point_idx += 1

                marker.points[point_idx] = self._create_point(
                    vertices[to_idx][0],
                    vertices[to_idx][1],
                    vertices[to_idx][2]
                )
                point_idx += 1

    def get_ros_message(self) -> MarkerArray:
        """
        Get the ROS message containing all markers

        Returns:
            MarkerArray message ready for publishing
        """
        return self.marker_array
