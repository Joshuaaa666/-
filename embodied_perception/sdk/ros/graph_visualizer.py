# Copyright 2025 Tencent. All rights reserved.
from typing import Any, Optional
import numpy as np
from visualization_msgs.msg import Marker, MarkerArray
from geometry_msgs.msg import Pose, Vector3
from sensor_msgs.msg import PointCloud2, PointField
from std_msgs.msg import ColorRGBA
from embodied_perception.sdk.ros.cube_wireframe import CubeWireframe, IS_ROS2
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.ros.graph_json_parser import GraphJsonParser
from embodied_perception.sdk.utils.config_loader import ConfigLoader


class BaseVisualizer:
    def __init__(self, ros_node: Optional[Any] = None, topic_suffix: str = "",
                 disable_edge_text=True, visualize_id=False):
        self.ros_node = ros_node
        self.topic_suffix = topic_suffix
        self.visualize_id = visualize_id

        # Load client config
        self.client_config, _ = ConfigLoader.load()
        self.base_frame_id = self.client_config['world_frame']

        self.object_level_name = "object"
        self.view_level_name = "view"
        self.room_level_name = "room"
        self.floor_level_name = "floor"

        self.graph_dict = {}
        self.graph_json_parser = GraphJsonParser(object_level_name=self.object_level_name,
                                                 view_level_name=self.view_level_name,
                                                 room_level_name=self.room_level_name,
                                                 floor_level_name=self.floor_level_name)

        self.lowlight_alpha = 0.05

        # Initialize color for text
        self._init_text_color()

        # Initialize cube wireframe visualizer
        self._init_cube_wireframe_for_vis()

        # Initialize object visualizer
        self._init_objects_for_vis()

        # Initialize object orientation arrow visualizer
        self._init_object_orientation_arrow_for_vis()

        # Initialize pointcloud visualizer
        self._init_pointcloud_for_vis()

        # Initialize scene node visualizer
        self._init_scene_nodes_for_vis()

        # Initialize scene cube visualizer
        self._init_scene_cubes_for_vis()

        # Initialize navigation points of scene visualizer
        self._init_scene_nav_points_for_vis()

        # Initialize edges visualizer
        self._init_edges_for_vis()

        # Initialize highlighted node IDs
        self._init_highlighted_node_ids_for_vis()

        self.disable_edge_text = disable_edge_text

        """Initialize the JSON loader with logger"""
        self.logger = ColoredLogger.get_logger(__name__)

    def set_to_highlight_vis_status(self):
        self.text_color = self.highlight_text_color

        self.cube_wireframe.update_color_and_linewidth(
            color=self.highlight_cube_wireframe_color, line_width=self.highlight_cube_wireframe_linewidth)

        self.object_color = self.highlight_object_color

        self.object_orientation_arrow_color = self.highlight_object_orientation_arrow_color

        self.pointcloud_alpha = self.highlight_pointcloud_alpha

        self.scene_nodes_level_colors = self.highlight_scene_nodes_level_colors

        self.scene_cube_colors = self.highlight_scene_cube_colors

        self.scene_nav_points_arrow_color = self.highlight_scene_nav_points_arrow_color

        self.arrow_colors = self.highlight_arrow_colors

    def set_to_lowlight_vis_status(self):
        self.text_color = self.lowlight_text_color

        self.cube_wireframe.update_color_and_linewidth(
            color=self.lowlight_cube_wireframe_color, line_width=self.lowlight_cube_wireframe_linewidth)

        self.object_color = self.lowlight_object_color

        self.object_orientation_arrow_color = self.lowlight_object_orientation_arrow_color

        self.pointcloud_alpha = self.lowlight_pointcloud_alpha

        self.scene_nodes_level_colors = self.lowlight_scene_nodes_level_colors

        self.scene_cube_colors = self.lowlight_scene_cube_colors

        self.scene_nav_points_arrow_color = self.lowlight_scene_nav_points_arrow_color

        self.arrow_colors = self.lowlight_arrow_colors

    def set_to_default_vis_status(self):
        self.text_color = self.default_text_color

        self.cube_wireframe.update_color_and_linewidth(
            color=self.default_cube_wireframe_color, line_width=self.default_cube_wireframe_linewidth)

        self.object_color = self.default_object_color

        self.object_orientation_arrow_color = self.default_object_orientation_arrow_color

        self.pointcloud_alpha = self.default_pointcloud_alpha

        self.scene_nodes_level_colors = self.default_scene_nodes_level_colors

        self.scene_cube_colors = self.default_scene_cube_colors

        self.scene_nav_points_arrow_color = self.default_scene_nav_points_arrow_color

        self.arrow_colors = self.default_arrow_colors

    def _get_adjacent_level(self, current_level, direction):
        """Get adjacent level name based on hierarchy

        Args:
            current_level (str): Current level name (object/view/room/floor)
            direction (str): 'up' or 'down' to specify direction

        Returns:
            str: Name of adjacent level, or None if no such level exists
        """
        if current_level not in self.hierarchy:
            self.logger.warning(f"Invalid level name: {current_level}")
            return None

        return self.hierarchy[current_level].get(direction)

    def _init_text_color(self):
        self.default_text_color = self._create_color(1.0, 0.0, 0.0, 1.0)
        self.highlight_text_color = self.default_text_color
        self.lowlight_text_color = self._modify_color_alpha(color=self.default_text_color, alpha=self.lowlight_alpha)
        self.text_color = self.default_text_color

    def _init_cube_wireframe_for_vis(self):
        r, g, b = 46.0 / 255.0, 139.0 / 255.0, 87.0 / 255.0
        self.default_cube_wireframe_color = self._create_color(r, g, b, 1.0)
        self.default_cube_wireframe_linewidth = 0.01

        self.highlight_cube_wireframe_color = self._create_color(1.0, 0.0, 0.0, 1.0)
        self.highlight_cube_wireframe_linewidth = 0.03

        self.lowlight_cube_wireframe_color = self._modify_color_alpha(
            color=self.default_cube_wireframe_color, alpha=self.lowlight_alpha)
        self.lowlight_cube_wireframe_linewidth = 0.01

        self.cube_wireframe = CubeWireframe(
            base_frame_id=self.base_frame_id,
            color=self.default_cube_wireframe_color,
            line_width=0.01,
            node=self.ros_node
        )
        self.cube_wireframe_extents = {}
        self.cube_wireframe_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/cube_wireframes{self.topic_suffix}',
            MarkerArray,
            queue_size=10)

    def _init_object_orientation_arrow_for_vis(self):
        r, g, b = 1.0, 0.0, 0.0
        self.default_object_orientation_arrow_color = self._create_color(r, g, b, 0.8)
        self.highlight_object_orientation_arrow_color = self.default_object_orientation_arrow_color
        self.lowlight_object_orientation_arrow_color = self._modify_color_alpha(
            color=self.default_object_orientation_arrow_color, alpha=self.lowlight_alpha)

        self.object_orientation_arrow_color = self.default_object_orientation_arrow_color
        self.object_orientation_arrows = []
        self.object_orientation_arrows_marker_array = MarkerArray()
        self.object_orientation_arrow_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/object_orientation_arrows{self.topic_suffix}',
            MarkerArray, queue_size=10)

    def _init_objects_for_vis(self):
        r, g, b = 1.0, 0.0, 0.0
        self.default_object_color = self._create_color(r, g, b, 0.6)
        self.highlight_object_color = self.default_object_color
        self.lowlight_object_color = self._modify_color_alpha(
            color=self.default_object_color, alpha=self.lowlight_alpha)

        self.object_color = self.default_object_color
        self.objects_pose3d = []
        self.objects_marker_array = MarkerArray()
        # Support `id` or `label`
        self.obj_vis_text = "id" if self.visualize_id else "label"
        if self.obj_vis_text != 'id' and self.obj_vis_text != 'label':
            raise ValueError(f"Invalid object visualization text: {self.obj_vis_text}")
        self.object_pose3d_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/object_pose3d{self.topic_suffix}',
            MarkerArray,
            queue_size=10)

    def _init_pointcloud_for_vis(self):
        self.default_pointcloud_alpha = 255.0
        self.highlight_pointcloud_alpha = 255.0
        self.lowlight_pointcloud_alpha = 255.0 * self.lowlight_alpha

        self.pointcloud_alpha = self.default_pointcloud_alpha

        # Note(popshzhang): Can't clear the RVIZ when publishing an empty point cloud.
        # Must publish at least one point to clear the old one.
        # Create a PointCloud2 message with single point at origin
        header = RosBridge.create_header(self.base_frame_id, node=self.ros_node)
        self.pointcloud_fields = [
            PointField(name='x', offset=0, datatype=PointField.FLOAT32, count=1),
            PointField(name='y', offset=4, datatype=PointField.FLOAT32, count=1),
            PointField(name='z', offset=8, datatype=PointField.FLOAT32, count=1),
            PointField(name='rgba', offset=12, datatype=PointField.UINT32, count=1)
        ]
        # Create single point data [x, y, z, r, g, b]
        point_data = np.array([[0.0, 0.0, 0.0, 0]], dtype=np.float32)
        self.empty_pointcloud2 = PointCloud2(
            header=header,
            height=1,
            width=1,  # Single point
            fields=self.pointcloud_fields,
            is_bigendian=False,
            point_step=16,  # 12 (xyz) + 4 (rgba)
            row_step=16,
            data=point_data.tobytes(),
            is_dense=True
        )

        self.objects_pointcloud = []
        self.objects_pointcloud_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/objects_pointcloud{self.topic_suffix}',
            PointCloud2,
            queue_size=10)

    def _init_scene_nodes_for_vis(self):
        view_level_r, view_level_g, view_level_b = 255.0 / 255.0, 89.0 / 255.0, 204.0 / 255.0
        room_level_r, room_level_g, room_level_b = 107.0 / 255.0, 89.0 / 255.0, 204.0 / 255.0
        floor_level_r, floor_level_g, floor_level_b = 107.0 / 255.0, 69.0 / 255.0, 0.0 / 255.0
        self.default_scene_nodes_level_colors = {
            self.view_level_name: self._create_color(view_level_r, view_level_g, view_level_b, 0.3),
            self.room_level_name: self._create_color(room_level_r, room_level_g, room_level_b, 0.3),
            self.floor_level_name: self._create_color(floor_level_r, floor_level_g, floor_level_b, 0.3),
        }

        self.highlight_scene_nodes_level_colors = {
            self.view_level_name: self._create_color(view_level_r, view_level_g, view_level_b, 0.6),
            self.room_level_name: self._create_color(room_level_r, room_level_g, room_level_b, 0.6),
            self.floor_level_name: self._create_color(floor_level_r, floor_level_g, floor_level_b, 0.6),
        }

        self.lowlight_scene_nodes_level_colors = {
            self.view_level_name: self._create_color(view_level_r, view_level_g, view_level_b, self.lowlight_alpha),
            self.room_level_name: self._create_color(room_level_r, room_level_g, room_level_b, self.lowlight_alpha),
            self.floor_level_name: self._create_color(floor_level_r, floor_level_g, floor_level_b,
                                                      self.lowlight_alpha),
        }

        self.scene_nodes_level_colors = self.default_scene_nodes_level_colors
        self.scene_nodes_pose3d = []
        self.scene_nodes_marker_array = MarkerArray()
        self.scene_node_pose3d_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/scene_node_pose3d{self.topic_suffix}',
            MarkerArray,
            queue_size=10)

    def _init_scene_cubes_for_vis(self):
        self.scene_type = [
            "Living Room",
            "Bedroom",
            "Kitchen",
            "Dining Room",
            "Bathroom",
            "Corridor",
            "Meeting Room",
            "Office",
            "Elevator Entrance"
        ]

        # Only support RoomNode for now
        self.default_scene_cube_colors = [
            self._create_color(107.0 / 255.0, 89.0 / 255.0, 204.0 / 255.0, 0.2),  # 0 Scene
            self._create_color(255.0 / 255.0, 218.0 / 255.0, 185.0 / 255.0, 0.2),  # 1 Scene
            self._create_color(0.0 / 255.0, 245.0 / 255.0, 255.0 / 255.0, 0.2),  # 2 Scene
            self._create_color(78.0 / 255.0, 238.0 / 255.0, 148.0 / 255.0, 0.2),  # 3 Scene
            self._create_color(0.0 / 255.0, 205.0 / 255.0, 0.0 / 255.0, 0.2),  # 4 Scene
            self._create_color(255.0 / 255.0, 185.0 / 255.0, 15.0 / 255.0, 0.2),  # 5 Scene
            self._create_color(160.0 / 255.0, 82.0 / 255.0, 45.0 / 255.0, 0.2),  # 6 Scene
            self._create_color(255.0 / 255.0, 127.0 / 255.0, 36.0 / 255.0, 0.2),  # 7 Scene
            self._create_color(205.0 / 255.0, 186.0 / 255.0, 36.0 / 150.0, 0.2),  # 8 Scene
            self._create_color(224.0 / 255.0, 102.0 / 255.0, 255.0 / 150.0, 0.2),  # 9 Scene
        ]
        if len(self.scene_type) > len(self.default_scene_cube_colors):
            self.logger.warning(f"Not enough colors defined for all scene types, directly expand the duplicate data")
            # Extend self.default_scene_cube_colors with last color to match `self.scene_type` length
            last_color = self.default_scene_cube_colors[-1]
            self.default_scene_cube_colors.extend(
                [last_color] * (len(self.scene_type) - len(self.default_scene_cube_colors)))

        self.highlight_scene_cube_colors = []
        self.lowlight_scene_cube_colors = []
        for color in self.default_scene_cube_colors:
            self.highlight_scene_cube_colors.append(self._modify_color_alpha(color=color, alpha=0.4))
            self.lowlight_scene_cube_colors.append(self._modify_color_alpha(color=color, alpha=self.lowlight_alpha))

        self.scene_cube_colors = self.default_scene_cube_colors
        self.scene_cubes = []
        self.scene_cubes_marker_array = MarkerArray()
        self.scene_cubes_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/scene_cube{self.topic_suffix}',
            MarkerArray,
            queue_size=10)

    def _init_scene_nav_points_for_vis(self):
        r, g, b = 131.0 / 255.0, 111.0 / 255.0, 255.0 / 255.0
        self.default_scene_nav_points_arrow_color = self._create_color(r, g, b, 0.8)
        self.highlight_scene_nav_points_arrow_color = self.default_scene_nav_points_arrow_color
        self.lowlight_scene_nav_points_arrow_color = self._modify_color_alpha(
            color=self.default_scene_nav_points_arrow_color, alpha=self.lowlight_alpha)

        self.scene_nav_points_arrow_color = self.default_scene_nav_points_arrow_color
        self.scene_nav_points_arrows = []
        self.scene_nav_points_arrows_marker_array = MarkerArray()
        self.scene_nav_points_arrow_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/scene_nav_points_arrows{self.topic_suffix}',
            MarkerArray, queue_size=10)

    def _init_edges_for_vis(self):
        # Define hierarchy relationships
        self.hierarchy = {
            self.object_level_name: {
                "up": self.view_level_name,
                "down": None
            },
            self.view_level_name: {
                "up": self.room_level_name,
                "down": self.object_level_name
            },
            self.room_level_name: {
                "up": self.floor_level_name,
                "down": self.view_level_name
            },
            self.floor_level_name: {
                "up": None,
                "down": self.room_level_name
            }
        }

        self.inner_edge_name = "inner"
        self.downward_edge_name = "downward"
        self.upward_edge_name = "upward"

        # Define color schemes for different levels
        inner_edge_color_r, inner_edge_color_g, inner_edge_color_b = 0.0 / 255.0, 0.0 / 255.0, 0.0 / 255.0
        downward_edge_color_r, downward_edge_color_g, downward_edge_color_b = \
            107.0 / 255.0, 89.0 / 255.0, 204.0 / 255.0
        upward_edge_color_r, upward_edge_color_g, upward_edge_color_b = 127.0 / 255.0, 127.0 / 255.0, 127.0 / 255.0
        self.default_arrow_colors = {
            self.inner_edge_name: self._create_color(inner_edge_color_r, inner_edge_color_g, inner_edge_color_b, 0.3),
            self.downward_edge_name: self._create_color(downward_edge_color_r, downward_edge_color_g,
                                                        downward_edge_color_b, 0.3),
            self.upward_edge_name: self._create_color(upward_edge_color_r, upward_edge_color_g,
                                                      upward_edge_color_b, 0.3),
        }
        self.highlight_arrow_colors = {
            self.inner_edge_name: self._create_color(inner_edge_color_r, inner_edge_color_g,
                                                     inner_edge_color_b, 0.6),
            self.downward_edge_name: self._create_color(downward_edge_color_r, downward_edge_color_g,
                                                        downward_edge_color_b, 0.6),
            self.upward_edge_name: self._create_color(upward_edge_color_r, upward_edge_color_g,
                                                      upward_edge_color_b, 0.6),
        }
        self.lowlight_arrow_colors = {
            self.inner_edge_name: self._create_color(inner_edge_color_r, inner_edge_color_g, inner_edge_color_b,
                                                     self.lowlight_alpha),
            self.downward_edge_name: self._create_color(downward_edge_color_r, downward_edge_color_g,
                                                        downward_edge_color_b,
                                                        self.lowlight_alpha),
            self.upward_edge_name: self._create_color(upward_edge_color_r, upward_edge_color_g, upward_edge_color_b,
                                                      self.lowlight_alpha),
        }

        self.arrow_colors = self.default_arrow_colors
        self.edges = []
        self.edges_marker_array = MarkerArray()
        self.edge_pub = RosBridge.create_publisher(
            self.ros_node,
            f'perception/hierarchical_graph/edges{self.topic_suffix}',
            MarkerArray, queue_size=10)

    def _init_highlighted_node_ids_for_vis(self):
        self.node_id_with_color_forcube_wireframe = {}

    def _create_color(self, r, g, b, a=1.0):
        """Create ColorRGBA message helper"""
        if IS_ROS2:
            return ColorRGBA(r=float(r), g=float(g), b=float(b), a=float(a))
        else:
            return ColorRGBA(float(r), float(g), float(b), float(a))

    def _modify_color_alpha(self, color, alpha):
        """
        Set alpha value for all scene cube colors
        """
        return self._create_color(color.r, color.g, color.b, alpha)

    def clear(self):
        self._clear_cube_wireframes_marker_array()
        self._clear_scene_nodes_marker_array()
        self._clear_objects_marker_array()
        self._clear_objects_pointlcoud()
        self._clear_scene_cubes_marker_array()
        self._clear_edges_marker_array()

    def _collect_direct_node_ids(self, highlighted_node_ids: list, collected_ids: set):
        for _, level_nodes in self.graph_dict.items():
            for node_id, node in level_nodes.items():
                if node_id in highlighted_node_ids:
                    # Collect related nodes from relations
                    if 'relations' in node and node['relations']:
                        for related_id in node['relations'].keys():
                            if related_id not in collected_ids:
                                collected_ids.add(related_id)

                    # Collect parent nodes
                    if 'parent' in node and node['parent']:
                        for parent_id in node['parent']:
                            if parent_id not in collected_ids:
                                collected_ids.add(parent_id)

                    # Collect child nodes
                    if 'child' in node and node['child']:
                        for child_id in node['child']:
                            if child_id not in collected_ids:
                                collected_ids.add(child_id)

    def _collect_related_node_ids(self, highlighted_node_ids: list, collected_ids: set):
        for _, level_nodes in self.graph_dict.items():
            for node_id, node in level_nodes.items():
                # Skip if already collected
                if node_id in collected_ids:
                    continue

                # Check if this node references any collected node
                should_collect = False

                # Check relations
                if 'relations' in node and node['relations']:
                    for related_id in node['relations'].keys():
                        if related_id in highlighted_node_ids:
                            should_collect = True
                            break

                # Check parents
                if not should_collect and 'parent' in node and node['parent']:
                    for parent_id in node['parent']:
                        if parent_id in highlighted_node_ids:
                            should_collect = True
                            break

                # Check children
                if not should_collect and 'child' in node and node['child']:
                    for child_id in node['child']:
                        if child_id in highlighted_node_ids:
                            should_collect = True
                            break

                if should_collect:
                    collected_ids.add(node_id)

    def extract_part_graph_by_node_ids(self, highlighted_node_ids: list) -> dict:
        """
        Extract a subgraph containing only the specified node IDs and their related nodes.

        Args:
            highlighted_node_ids: List of node IDs to include in the subgraph

        Returns:
            dict: A dictionary containing all nodes in the subgraph, with node IDs as keys
        """
        collected_ids = set(highlighted_node_ids)

        # First collect all directly specified nodes
        self._collect_direct_node_ids(highlighted_node_ids, collected_ids)

        # Note(popshzhang): Second pass below is necessary for edge might be in two directions

        # Second pass: collect all nodes that reference any node in collected_ids
        self._collect_related_node_ids(highlighted_node_ids, collected_ids)

        import copy
        part_graph = []
        for _, level_nodes in self.graph_dict.items():
            for node_id, node in level_nodes.items():
                if node_id in collected_ids:
                    part_graph.append(copy.deepcopy(node))

        self.logger.info(f"Extracted {len(part_graph)} nodes for part graph")
        return part_graph, collected_ids

    def _reset(self):
        self.cube_wireframe_extents = {}
        self.node_id_with_color_forcube_wireframe = {}
        self.objects_pose3d = []
        self.object_orientation_arrows = []
        self.objects_pointcloud = []
        self.scene_nodes_pose3d = []
        self.scene_cubes = []
        self.scene_nav_points_arrows = []
        self.edges = []

    def _set_cube_wireframe_extents(self, level_nodes):
        """
        Extract all bbox3d from object nodes in the pipeline and convert to wireframe extents

        Args:
            level_nodes: List of object nodes containing bbox3d information
        """
        extents = {}
        for node_id, node in level_nodes.items():
            if isinstance(node, dict) and 'bbox3d' in node and node['bbox3d'] is not None:
                extents[node_id] = node['bbox3d']

        if extents:
            self.cube_wireframe_extents.update(extents)

    def _set_objects(self, object_nodes):
        objects_pose3d = []
        for _, node in object_nodes.items():
            self.logger.check(isinstance(node, dict), f"Node {node['id']} is not an dict")
            self.logger.check(node['position'] is not None, f"Node {node['id']} has no position")
            self.logger.check(node['label'] is not None, f"Node {node['id']} has no label")
            objects_pose3d.append({
                'position': node['position'],
                'label': node['label'] if 'label' in node and node['label'] is not None else 'unknown',
                'id': node['id'].split('-')[0] if 'id' in node and node['id'] is not None else 'unknown'
            })

        self.objects_pose3d.extend(objects_pose3d)

    def _set_objects_orientation_arrows(self, object_nodes):
        orientation_arrows = []
        for _, node in object_nodes.items():
            self.logger.check(isinstance(node, dict), f"Node {node['id']} is not an dict")
            self.logger.check(node['position'] is not None, f"Node {node['id']} has no position")
            if 'bbox3d' not in node or not node['bbox3d']:
                continue
            if 'direction_point' not in node['bbox3d'] or not node['bbox3d']['direction_point']:
                continue

            # If distance is less than 10cm, extend the to position
            from_pos = np.array(node['position'])
            to_pos = np.array(node['bbox3d']['direction_point'])
            direction = to_pos - from_pos
            distance = np.linalg.norm(direction)
            # 0.1 meters = 10cm
            min_arrow_length = 0.2
            if distance < min_arrow_length:
                # Avoid division by zero
                unit_direction = direction / (distance + 1e-6)
                to_pos = from_pos + unit_direction * min_arrow_length
            orientation_arrows.append({
                'from': node['position'],
                'to': to_pos.tolist()
            })
        self.object_orientation_arrows.extend(orientation_arrows)

    def _set_objects_pointcloud(self, object_nodes):
        """Set the pointcloud data"""
        objects_pointcloud = []
        for _, node in object_nodes.items():
            self.logger.check(isinstance(node, dict), f"Node {node['id']} is not an dict")
            if 'pointcloud' not in node or not node['pointcloud']:
                continue
            objects_pointcloud.extend(node['pointcloud'])

        if objects_pointcloud:
            self.objects_pointcloud.extend(objects_pointcloud)

    # Nodes include views except for objects
    def _set_view_nodes(self, scene_nodes, level_type):
        scene_nodes_pose3d = []
        for _, node in scene_nodes.items():
            self.logger.check(node['pose'] is not None, f"Node {node['id']} has no pose")
            self.logger.check(node['pose']['position'] is not None, f"Node {node['id']}'s pose has no position")
            self.logger.check(node['label'] is not None, f"Node {node['id']} has no label")
            scene_nodes_pose3d.append({
                'position': node['pose']['position'],
                'level': level_type,
                'label': node['label'] if 'label' in node and node['label'] is not None else 'unknown'
            })

        self.scene_nodes_pose3d.extend(scene_nodes_pose3d)

    # Nodes include rooms and floors except for objects
    def _set_room_and_floor_nodes(self, scene_nodes, level_type):
        scene_nodes_pose3d = []
        for _, node in scene_nodes.items():
            self.logger.check(node['position'] is not None, f"Node {node['id']} has no position")
            self.logger.check(node['label'] is not None, f"Node {node['id']} has no label")
            scene_nodes_pose3d.append({
                'position': node['position'],
                'level': level_type,
                'label': node['label'] if 'label' in node and node['label'] is not None else 'unknown'
            })

        self.scene_nodes_pose3d.extend(scene_nodes_pose3d)

    # Nodes include rooms only for now
    def _set_scene_cubes(self, scene_nodes, level_type):
        scene_cubes = []
        for _, node in scene_nodes.items():
            self.logger.check('bbox3d' in node, f"Node {node['id']} has no bbox3d attribute")
            if node['bbox3d'] is None:
                continue
            self.logger.check(node['label'] is not None, f"Node {node['id']}'s label is None")
            scene_cubes.append({
                'bbox3d': node['bbox3d'],
                'level': level_type,
                'label': node['label'] if 'label' in node and node['label'] is not None else 'unknown'
            })
        if not scene_cubes:
            return

        self.scene_cubes.extend(scene_cubes)

    def _set_scene_nav_points_arrows(self, scene_nodes):
        nav_point_arrows = []
        arrow_length = 0.4
        for _, node in scene_nodes.items():
            if 'navigation_points' not in node or not node['navigation_points']:
                continue

            # Iterate through all navigation points
            for navigation_point in node['navigation_points']:
                from_pos = np.array(navigation_point['position'])
                # Calculate to_pos by extending 20cm along rotation direction
                rotation = navigation_point['rotation']
                # Convert quaternion to rotation matrix
                from scipy.spatial.transform import Rotation
                rot = Rotation.from_quat(rotation).as_matrix()
                # Extend 20cm along the forward direction (x-axis in local frame)
                direction = rot[:, 0]  # First column is forward direction
                to_pos = from_pos + direction * arrow_length
                nav_point_arrows.append({
                    'from': from_pos.tolist(),
                    'to': to_pos.tolist()
                })
        self.scene_nav_points_arrows.extend(nav_point_arrows)

    def _find_inner_edges(self, src_id, scoped_node_ids, target_node, nodes, edges):
        for target_id, relation_type in target_node['relations'].items():
            dst_id = target_id
            if scoped_node_ids is not None and \
                    (src_id not in scoped_node_ids or dst_id not in scoped_node_ids):
                continue

            if src_id not in nodes:
                self.logger.error(f"Source node {src_id} not found when setting edges")
                self.logger.info(f"Relations information: {target_node['id']} -> {target_node['relations']}")
            src_node = nodes[src_id]
            if dst_id not in nodes:
                self.logger.error(f"Destination node {dst_id} not found when setting edges")
                self.logger.info(f"Relations information: {target_node['id']} -> {target_node['relations']}")
            dst_node = nodes[dst_id]
            if src_node['type'] == self.view_level_name:
                src_position = src_node['pose']['position']
            else:
                src_position = src_node['position']

            if dst_node['type'] == self.view_level_name:
                dst_position = dst_node['pose']['position']
            else:
                dst_position = dst_node['position']

            edge_type = self.inner_edge_name

            # TODO(popshzhang): The sides may be drawn repeatedly?
            edges.append({
                'src_id': src_id,
                'src_position': src_position,
                'dst_id': dst_id,
                'dst_position': dst_position,
                'relation': relation_type,
                'type': edge_type
            })

    def _find_upward_edges(self, src_id, scoped_node_ids, target_node, nodes, edges):
        for parent_id in target_node['parent']:
            dst_id = parent_id
            if scoped_node_ids is not None and \
                    (src_id not in scoped_node_ids or dst_id not in scoped_node_ids):
                continue

            if src_id not in nodes:
                self.logger.error(f"Source node {src_id} not found when setting edges")
                self.logger.info(f"Parent information: {target_node['id']} -> {target_node['parent']}")
            src_node = nodes[src_id]
            current_level = target_node['type']
            while True:
                parent_level = self._get_adjacent_level(current_level, "up")
                if parent_level is None:
                    break

                current_level = parent_level

                if dst_id not in self.graph_dict[parent_level]:
                    self.logger.warning(f"Parent node {dst_id} not found in {parent_level}")
                    continue

                dst_node = self.graph_dict[parent_level].get(dst_id)
                if src_node['type'] == self.view_level_name:
                    src_position = src_node['pose']['position']
                else:
                    src_position = src_node['position']

                if dst_node['type'] == self.view_level_name:
                    dst_position = dst_node['pose']['position']
                else:
                    dst_position = dst_node['position']

                edge_type = self.upward_edge_name

                edges.append({
                    'src_id': src_id,
                    'src_position': src_position,
                    'dst_id': dst_id,
                    'dst_position': dst_position,
                    'relation': 'child_of',
                    'type': edge_type
                })
                break

    def _find_downward_edges(self, src_id, scoped_node_ids, target_node, nodes, edges):
        for child_id in target_node['child']:
            dst_id = child_id
            if scoped_node_ids is not None and \
                    (src_id not in scoped_node_ids or dst_id not in scoped_node_ids):
                continue

            if src_id not in nodes:
                self.logger.error(f"Source node {src_id} not found when setting edges")
                self.logger.info(f"Child information: {target_node['id']} -> {target_node['child']}")
            src_node = nodes[src_id]
            current_level = target_node['type']
            while True:
                child_level = self._get_adjacent_level(current_level, "down")
                if child_level is None:
                    break
                current_level = child_level

                if dst_id not in self.graph_dict[child_level]:
                    self.logger.warning(f"Children node {dst_id} not found in {child_level}")
                    continue

                dst_node = self.graph_dict[child_level].get(dst_id)
                if src_node['type'] == self.view_level_name:
                    src_position = src_node['pose']['position']
                else:
                    src_position = src_node['position']

                if dst_node['type'] == self.view_level_name:
                    dst_position = dst_node['pose']['position']
                else:
                    dst_position = dst_node['position']

                edge_type = self.downward_edge_name

                edges.append({
                    'src_id': src_id,
                    'src_position': src_position,
                    'dst_id': dst_id,
                    'dst_position': dst_position,
                    'relation': 'parent_of',
                    'type': edge_type
                })
                break

    def _set_edges(self, nodes, scoped_node_ids=None):
        """
        Collect all edges between nodes and store their source/destination info
        """
        edges = []
        for _, node in nodes.items():
            src_id = node['id']
            # Generate inner edges
            if 'relations' in node and node['relations']:
                self._find_inner_edges(src_id, scoped_node_ids, node, nodes, edges)

            # Generate upward edges
            if 'parent' in node and node['parent']:
                self._find_upward_edges(src_id, scoped_node_ids, node, nodes, edges)

            # Generate downward edges
            if 'child' in node and node['child']:
                self._find_downward_edges(src_id, scoped_node_ids, node, nodes, edges)

        self.edges.extend(edges)

    def _gen_node_id_with_color_for_cube_wireframe(self, highlighted_node_ids, scoped_node_ids):
        # Default green color
        green_color = self._create_color(46.0 / 255.0, 139.0 / 255.0, 87.0 / 255.0, 1.0)

        # Clear previous mapping
        self.node_id_with_color_forcube_wireframe.clear()
        for node_id in scoped_node_ids:
            # Use highlight color if node is in highlighted_node_ids
            if node_id in highlighted_node_ids:
                self.node_id_with_color_forcube_wireframe[node_id] = self.highlight_cube_wireframe_color
            # Use green color otherwise
            else:
                self.node_id_with_color_forcube_wireframe[node_id] = green_color

    def visualize(self, graph_json: dict, highlighted_node_ids=None, scoped_node_ids=None):
        self.logger.info("Start visualizing graph")
        self.graph_json_parser(graph_json)
        self.graph_dict = self.graph_json_parser.graph_dict

        self._reset()

        # Iterate through graph_dict to get key-value pairs
        for level, level_nodes in self.graph_dict.items():
            # Skip empty level
            if not level_nodes:
                continue

            # Process nodes based on their level
            if level == self.object_level_name:
                if highlighted_node_ids is not None and highlighted_node_ids:
                    self._gen_node_id_with_color_for_cube_wireframe(highlighted_node_ids, scoped_node_ids)
                self._set_cube_wireframe_extents(level_nodes)
                self._set_objects(level_nodes)
                self._set_objects_orientation_arrows(level_nodes)
                self._set_objects_pointcloud(level_nodes)
            elif level == self.view_level_name:
                # Add scene level processing here if needed
                self._set_view_nodes(level_nodes, self.view_level_name)
            elif level == self.room_level_name:
                # Add scene level processing here if needed
                self._set_room_and_floor_nodes(level_nodes, self.room_level_name)
                self._set_scene_cubes(level_nodes, self.room_level_name)
                self._set_scene_nav_points_arrows(level_nodes)
            elif level == self.floor_level_name:
                # Add scene level processing here if needed
                self._set_room_and_floor_nodes(level_nodes, self.floor_level_name)
            else:
                self.logger.warning(f"Unhandled group level: {level}")

            # Process common node properties
            self._set_edges(level_nodes, scoped_node_ids=scoped_node_ids)

        self._publish()

    def _clear_cube_wireframes_marker_array(self):
        # Convert previous markers to DELETE action and publish
        cube_wireframes_marker_array = self.cube_wireframe.get_ros_message()
        for marker in cube_wireframes_marker_array.markers:
            marker.action = Marker.DELETE
        if cube_wireframes_marker_array.markers:
            self.cube_wireframe_pub.publish(cube_wireframes_marker_array)

    def _publish_cube_wireframes(self):
        """Publish cube wireframe visualization"""
        self._clear_cube_wireframes_marker_array()
        self.cube_wireframe.update(extents=self.cube_wireframe_extents,
                                   node_id_with_color_forcube_wireframe=self.node_id_with_color_forcube_wireframe)
        self.cube_wireframe_pub.publish(self.cube_wireframe.get_ros_message())

    def _clear_objects_marker_array(self):
        # Convert previous markers to DELETE action and publish
        for marker in self.objects_marker_array.markers:
            marker.action = Marker.DELETE
        if self.objects_marker_array.markers:
            self.object_pose3d_pub.publish(self.objects_marker_array)
        # Clear previous markers and prepare for new ones
        self.objects_marker_array.markers.clear()

    def _publish_objects(self):
        self._clear_objects_marker_array()
        for idx, pos3d in enumerate(self.objects_pose3d):

            scale = Vector3()
            scale.x = 0.06
            scale.y = 0.06
            scale.z = 0.06

            # Add sphere marker
            marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx * 2,
                type=Marker.SPHERE,
                pose=Pose(
                    position=self.cube_wireframe._create_point(*pos3d['position']),
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                scale=scale,
                color=self.object_color
            )
            self.objects_marker_array.markers.append(marker)

            text_scale = Vector3()
            text_scale.x = 0.1
            text_scale.y = 0.1
            text_scale.z = 0.1

            text_marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx * 2 + 1,
                type=Marker.TEXT_VIEW_FACING,
                pose=Pose(
                    position=self.cube_wireframe._create_point(*pos3d['position']),
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                scale=text_scale,
                color=self.object_color,
                text=pos3d[self.obj_vis_text]
            )
            self.objects_marker_array.markers.append(text_marker)

        self.object_pose3d_pub.publish(self.objects_marker_array)

    def _clear_object_orientation_arrows_marker_array(self):
        # Convert previous markers to DELETE action and publish
        for marker in self.object_orientation_arrows_marker_array.markers:
            marker.action = Marker.DELETE
        if self.object_orientation_arrows_marker_array.markers:
            self.object_orientation_arrow_pub.publish(self.object_orientation_arrows_marker_array)
        # Clear previous markers and prepare for new ones
        self.object_orientation_arrows_marker_array.markers.clear()

    def _publish_objects_orientation_arrows(self):
        self._clear_object_orientation_arrows_marker_array()
        for idx, arrow in enumerate(self.object_orientation_arrows):
            scale = Vector3()
            scale.x = 0.04  # shaft diameter
            scale.y = 0.1  # head diameter
            scale.z = 0.1  # head length

            marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx,  # Use even IDs for spheres
                pose=Pose(
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                type=Marker.ARROW,
                points=[
                    self.cube_wireframe._create_point(*arrow['from']),
                    self.cube_wireframe._create_point(*arrow['to'])
                ],
                scale=scale,
                color=self.object_orientation_arrow_color
            )
            self.object_orientation_arrows_marker_array.markers.append(marker)

        self.object_orientation_arrow_pub.publish(self.object_orientation_arrows_marker_array)

    def _clear_objects_pointlcoud(self):
        """Clear objects pointcloud by publishing an empty PointCloud2 message"""
        self.empty_pointcloud2.header = RosBridge.create_header(self.base_frame_id, node=self.ros_node)
        self.objects_pointcloud_pub.publish(self.empty_pointcloud2)

    def _publish_objects_pointcloud(self):
        """Publish object pointcloud data in format [[x,y,z,r,g,b],...] as PointCloud2 message"""
        if not self.objects_pointcloud:
            return

        # Convert pointcloud data to numpy array with proper dtype
        points = np.array(self.objects_pointcloud, dtype=np.float32)

        # Separate coordinates (float32) and colors (uint8)
        coords = points[:, :3].astype(np.float32)  # x,y,z as float32
        colors = points[:, 3:6].astype(np.uint8)   # r,g,b as uint8
        # Add fixed alpha channel (255 = fully opaque)
        alphas = np.full(len(points), self.pointcloud_alpha, dtype=np.uint8)

        # Create structured array with proper data types
        structured_points = np.zeros(len(points), dtype=[
            ('x', np.float32),
            ('y', np.float32),
            ('z', np.float32),
            ('rgba', np.uint32)  # Packed RGBA as single uint32
        ])

        # Fill structured array
        structured_points['x'] = coords[:, 0]
        structured_points['y'] = coords[:, 1]
        structured_points['z'] = coords[:, 2]
        # Pack RGBA into single uint32 (0xAARRGGBB)
        structured_points['rgba'] = (alphas.astype(np.uint32) << 24) | \
            (colors[:, 0].astype(np.uint32) << 16) | \
            (colors[:, 1].astype(np.uint32) << 8) | \
            (colors[:, 2].astype(np.uint32))

        # Create PointCloud2 message
        header = RosBridge.create_header(self.base_frame_id, node=self.ros_node)
        pointcloud2 = PointCloud2(
            header=header,
            height=1,
            width=len(structured_points),
            fields=self.pointcloud_fields,
            is_bigendian=False,
            point_step=16,  # 12 (xyz) + 4 (rgb)
            row_step=16 * len(structured_points),
            data=structured_points.tobytes(),
            is_dense=False
        )

        self.objects_pointcloud_pub.publish(pointcloud2)

    def _clear_scene_nodes_marker_array(self):
        # Convert previous markers to DELETE action and publish
        for marker in self.scene_nodes_marker_array.markers:
            marker.action = Marker.DELETE
        if self.scene_nodes_marker_array.markers:
            self.scene_node_pose3d_pub.publish(self.scene_nodes_marker_array)
        # Clear previous markers and prepare for new ones
        self.scene_nodes_marker_array.markers.clear()

    def _publish_scene_nodes(self):
        self._clear_scene_nodes_marker_array()
        for idx, scene_node in enumerate(self.scene_nodes_pose3d):
            scale = Vector3()
            scale.x = 0.2
            scale.y = 0.2
            scale.z = 0.2

            marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx * 2,
                type=Marker.CUBE,
                pose=Pose(
                    position=self.cube_wireframe._create_point(*scene_node['position']),
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                scale=scale,
                color=self.scene_nodes_level_colors.get(scene_node['level'])
            )
            self.scene_nodes_marker_array.markers.append(marker)

            text_scale = Vector3()
            text_scale.x = 0.1
            text_scale.y = 0.1
            text_scale.z = 0.1

            text_marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx * 2 + 1,
                type=Marker.TEXT_VIEW_FACING,
                pose=Pose(
                    position=self.cube_wireframe._create_point(*scene_node['position']),
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                scale=text_scale,
                color=self.text_color,
                text=scene_node['label']
            )
            self.scene_nodes_marker_array.markers.append(text_marker)

        self.scene_node_pose3d_pub.publish(self.scene_nodes_marker_array)

    def _clear_scene_cubes_marker_array(self):
        # Convert previous markers to DELETE action and publish
        for marker in self.scene_cubes_marker_array.markers:
            marker.action = Marker.DELETE
        if self.scene_cubes_marker_array.markers:
            self.scene_cubes_pub.publish(self.scene_cubes_marker_array)
        # Clear previous markers and prepare for new ones
        self.scene_cubes_marker_array.markers.clear()

    def _publish_scene_cubes(self):
        """Publish scene cube visualization"""
        self._clear_scene_cubes_marker_array()
        for idx, scene_cube in enumerate(self.scene_cubes):
            bbox3d = scene_cube['bbox3d']
            # Calculate scale from bbox3d dimensions
            scale = Vector3()
            center = None
            dummy_quat = [0, 0, 0, 1]
            if 'orient' in bbox3d:
                dummy_quat = bbox3d['orient']
            from scipy.spatial.transform import Rotation
            rot = Rotation.from_quat(dummy_quat).as_matrix()
            # Calculate center based on bbox3d format
            if isinstance(bbox3d, dict):
                if 'full' in bbox3d:
                    # Calculate center from 8 points
                    pt_list = np.array(bbox3d['full'])
                    # Rotate points to local coordinate system
                    pt_list_local = (rot.T @ (pt_list - np.mean(pt_list, axis=0)).T).T
                    min_pt = np.min(pt_list_local, axis=0)
                    max_pt = np.max(pt_list_local, axis=0)
                    scale.x = max_pt[0] - min_pt[0]
                    scale.y = max_pt[1] - min_pt[1]
                    scale.z = max_pt[2] - min_pt[2]
                    center = np.mean(pt_list, axis=0).tolist()
                elif 'min' in bbox3d and 'max' in bbox3d:
                    # Calculate center from min and max
                    min_pt = np.array(bbox3d['min'])
                    max_pt = np.array(bbox3d['max'])
                    scale.x = max_pt[0] - min_pt[0]
                    scale.y = max_pt[1] - min_pt[1]
                    scale.z = max_pt[2] - min_pt[2]
                    center = ((min_pt + max_pt) / 2).tolist()
                else:
                    self.logger.error("Invalid bbox3d format: must contain 'full' or 'min/max'")
                    return
            else:
                self.logger.error("bbox3d must be a dictionary")
                return

            # Update scene_cube position with calculated center
            scene_cube['position'] = center

            marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx * 2,
                type=Marker.CUBE,
                pose=Pose(
                    position=self.cube_wireframe._create_point(*scene_cube['position']),
                    orientation=self.cube_wireframe._create_quaternion(dummy_quat[0], dummy_quat[1],
                                                                       dummy_quat[2], dummy_quat[3])
                ),
                scale=scale,
                color=self.scene_cube_colors[self.scene_type.index(scene_cube['label'])]
                if scene_cube['label'] in self.scene_type else self.scene_cube_colors[-1]
            )
            self.scene_cubes_marker_array.markers.append(marker)

            text_scale = Vector3()
            text_scale.x = 0.1
            text_scale.y = 0.1
            text_scale.z = 0.1

            text_marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx * 2 + 1,
                type=Marker.TEXT_VIEW_FACING,
                pose=Pose(
                    position=self.cube_wireframe._create_point(*scene_cube['position']),
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                scale=text_scale,
                color=self.text_color,
                text=scene_cube['label']
            )
            self.scene_cubes_marker_array.markers.append(text_marker)

        self.scene_cubes_pub.publish(self.scene_cubes_marker_array)

    def _clear_scene_nav_points_arrows_marker_array(self):
        # Convert previous markers to DELETE action and publish
        for marker in self.scene_nav_points_arrows_marker_array.markers:
            marker.action = Marker.DELETE
        if self.scene_nav_points_arrows_marker_array.markers:
            self.scene_nav_points_arrow_pub.publish(self.scene_nav_points_arrows_marker_array)
        # Clear previous markers and prepare for new ones
        self.scene_nav_points_arrows_marker_array.markers.clear()

    def _publish_scene_nav_points(self):
        self._clear_scene_nav_points_arrows_marker_array()
        for idx, arrow in enumerate(self.scene_nav_points_arrows):
            scale = Vector3()
            scale.x = 0.04  # shaft diameter
            scale.y = 0.1   # head diameter
            scale.z = 0.1   # head length

            marker = Marker(
                header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                id=idx,  # Use even IDs for spheres
                pose=Pose(
                    orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                ),
                type=Marker.ARROW,
                points=[
                    self.cube_wireframe._create_point(*arrow['from']),
                    self.cube_wireframe._create_point(*arrow['to'])
                ],
                scale=scale,
                color=self.scene_nav_points_arrow_color
            )
            self.scene_nav_points_arrows_marker_array.markers.append(marker)

        self.scene_nav_points_arrow_pub.publish(self.scene_nav_points_arrows_marker_array)

    def _clear_edges_marker_array(self):
        # Convert previous markers to DELETE action and publish
        for marker in self.edges_marker_array.markers:
            marker.action = Marker.DELETE
        if self.edges_marker_array.markers:
            self.edge_pub.publish(self.edges_marker_array)
        # Clear previous markers and prepare for new ones
        self.edges_marker_array.markers.clear()

    def _publish_edges(self):
        """Publish edge visualization as arrows"""
        self._clear_edges_marker_array()
        for idx, edge in enumerate(self.edges):
            if edge['src_position'] and edge['dst_position']:
                if edge['type'] == self.upward_edge_name:
                    # Note(popshzhang): Only draw `downward` edges
                    continue

                scale = Vector3()
                scale.x = 0.01  # shaft diameter
                scale.y = 0.06  # head diameter
                scale.z = 0.15  # head length

                marker = Marker(
                    header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                    id=idx * 2,  # Use even IDs for spheres
                    pose=Pose(
                        orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                    ),
                    type=Marker.ARROW,
                    points=[
                        self.cube_wireframe._create_point(*edge['src_position']),
                        self.cube_wireframe._create_point(*edge['dst_position'])
                    ],
                    scale=scale,
                    color=self.arrow_colors[edge['type']]
                )
                self.edges_marker_array.markers.append(marker)

                if not self.disable_edge_text:
                    # Calculate midpoint for text
                    mid_x = (edge['src_position'][0] + edge['dst_position'][0]) / 2
                    mid_y = (edge['src_position'][1] + edge['dst_position'][1]) / 2
                    mid_z = (edge['src_position'][2] + edge['dst_position'][2]) / 2

                    text_scale = Vector3()
                    text_scale.x = 0.1
                    text_scale.y = 0.1
                    text_scale.z = 0.1

                    text_marker = Marker(
                        header=RosBridge.create_header(self.base_frame_id, node=self.ros_node),
                        id=idx * 2 + 1,
                        type=Marker.TEXT_VIEW_FACING,
                        pose=Pose(
                            position=self.cube_wireframe._create_point(mid_x, mid_y, mid_z),
                            orientation=self.cube_wireframe._create_quaternion(0, 0, 0, 1)
                        ),
                        scale=text_scale,
                        color=self.text_color,
                        text=str(edge['relation'])
                    )
                    self.edges_marker_array.markers.append(text_marker)

        self.edge_pub.publish(self.edges_marker_array)

    def _publish(self):
        self._publish_cube_wireframes()
        self._publish_objects()
        self._publish_objects_orientation_arrows()
        self._publish_objects_pointcloud()
        self._publish_scene_nodes()
        self._publish_scene_cubes()
        self._publish_scene_nav_points()
        self._publish_edges()


class GraphVisualizer():
    def __init__(self, ros_node: Optional[Any] = None, disable_edge_text=True):
        # Use it to visualize the full hierarchical graph
        self.full_graph_visualizer = BaseVisualizer(ros_node, disable_edge_text=disable_edge_text, visualize_id=False)

        # Use it to visualize the highlighted part of the hierarchical graph if needed
        self.part_graph_visualizer = BaseVisualizer(
            ros_node, topic_suffix="_part_graph", disable_edge_text=disable_edge_text, visualize_id=True)
        self.part_graph_visualizer.set_to_highlight_vis_status()

        """Initialize the JSON loader with logger"""
        self.logger = ColoredLogger.get_logger(__name__)

    def visualize_graph(self, graph_json: dict, highlighted_node_ids=None):
        self.logger.info("Visualizing the full graph")
        if highlighted_node_ids is not None and highlighted_node_ids:
            self.full_graph_visualizer.set_to_lowlight_vis_status()
        else:
            self.full_graph_visualizer.set_to_default_vis_status()
        # TODO(popshzhang): It's better to separate the parsing of JSON data.
        self.full_graph_visualizer.visualize(graph_json)

        if highlighted_node_ids is not None and highlighted_node_ids:
            self.logger.info("Visualizing the part graph")
            part_graph_json, scoped_node_ids = self.full_graph_visualizer.extract_part_graph_by_node_ids(
                highlighted_node_ids)
            self.part_graph_visualizer.visualize(part_graph_json,
                                                 highlighted_node_ids=highlighted_node_ids,
                                                 scoped_node_ids=scoped_node_ids)
        else:
            self.part_graph_visualizer.clear()
