#!/usr/bin/env python3
# Copyright 2025 Tencent. All rights reserved.
import rospy
from octomap_msgs.srv import BoundingBoxQuery
from geometry_msgs.msg import Point

from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.navigation.octomap_generator.map_saver import MapSaver


class OctomapModifier:
    """
    Octomap Height Cleaner Node

    This node provides functionality to clear voxels outside a specified height range
    using the octomap_server's clear_bbx service.
    """

    def __init__(self):
        self.ros_node = RosBridge.init_node("OctomapModifier")
        self.logger = ColoredLogger.get_logger(__name__)

        # Get parameters
        self.keep_height_min = rospy.get_param('~keep_height_min', 1.0)
        self.keep_height_max = rospy.get_param('~keep_height_max', 2.0)
        # For online scenarios
        self.enable_auto_clear = rospy.get_param('~enable_auto_clear', False)
        self.clear_interval = rospy.get_param('~clear_interval', 5.0)

        # Map saving parameters
        map_filename = rospy.get_param('~map_name', 'occ_map')
        map_root = rospy.get_param('~map_root', None)
        self.map_saver = MapSaver(map_filename=map_filename, map_root=map_root)

        # Get sensor max range from octomap_server
        self.sensor_max_range = rospy.get_param('/octomap_server/sensor_model/max_range', 200.0)
        self.logger.info(f"sensor_max_range: {self.sensor_max_range}")

        # Calculate map bounds automatically
        self.map_bounds_x_min = -self.sensor_max_range
        self.map_bounds_x_max = self.sensor_max_range
        self.map_bounds_y_min = -self.sensor_max_range
        self.map_bounds_y_max = self.sensor_max_range
        # TODO(popshzhang): Put to yaml files
        self.map_bounds_z_min = -2.0  # Fixed minimum height
        self.map_bounds_z_max = 2.0   # Fixed maximum height

        self._print_info()

        # Wait for octomap_server services
        self.logger.info("Waiting for octomap_server services...")
        self.octomap_server_clear_bbx = '/octomap_server/clear_bbx'
        RosBridge.wait_for_service(self.ros_node, self.octomap_server_clear_bbx)

        # Create service proxy
        self.clear_bbx_service = RosBridge.create_service_proxy(
            node=self.ros_node, service_name=self.octomap_server_clear_bbx, service_type=BoundingBoxQuery)

        self.logger.info("Octomap services connected successfully!")

        # Start automatic clearing if enabled
        if self.enable_auto_clear:
            self.timer = rospy.Timer(rospy.Duration(self.clear_interval), self.auto_clear_callback)
            self.logger.info(f"Automatic height clearing started with {self.clear_interval}s interval")

        self.logger.info("Octomap Height Cleaner is ready!")

    def _print_info(self):
        self.logger.info(f"Height cleaner initialized:")
        self.logger.info(f"  Keep height range: {self.keep_height_min}m to {self.keep_height_max}m")
        self.logger.info(f"  Sensor max range: {self.sensor_max_range}m")
        self.logger.info(f"  Map bounds: "
                         f"min[{self.map_bounds_x_min}, {self.map_bounds_y_min}, {self.map_bounds_z_min}], "
                         f"max[{self.map_bounds_x_max}, {self.map_bounds_y_max}, {self.map_bounds_z_max}]")
        if self.enable_auto_clear:
            self.logger.info(f"  Auto clear: {self.enable_auto_clear}, interval: {self.clear_interval}s")
        self.logger.info(f"  Map filename: {self.map_saver.map_filename}")

    def clear_height_range_outside(self, min_height, max_height):
        """
        Clear voxels outside the specified height range

        Args:
            min_height (float): Minimum height to keep (m)
            max_height (float): Maximum height to keep (m)

        Returns:
            bool: True if successful, False otherwise
        """
        try:
            success_count = 0

            # Clear below min_height
            if self.map_bounds_z_min < min_height:
                self.logger.info(f"Clearing voxels below {min_height}m...")

                min_pt = Point()
                min_pt.x = self.map_bounds_x_min
                min_pt.y = self.map_bounds_y_min
                min_pt.z = self.map_bounds_z_min

                max_pt = Point()
                max_pt.x = self.map_bounds_x_max
                max_pt.y = self.map_bounds_y_max
                max_pt.z = min_height

                response = self.clear_bbx_service(min_pt, max_pt)
                if response:
                    success_count += 1
                    self.logger.info(f"Successfully cleared voxels below {min_height}m")
                else:
                    self.logger.warning(f"Failed to clear voxels below {min_height}m")

            # Clear above max_height
            if self.map_bounds_z_max > max_height:
                self.logger.info(f"Clearing voxels above {max_height}m...")

                min_pt = Point()
                min_pt.x = self.map_bounds_x_min
                min_pt.y = self.map_bounds_y_min
                min_pt.z = max_height

                max_pt = Point()
                max_pt.x = self.map_bounds_x_max
                max_pt.y = self.map_bounds_y_max
                max_pt.z = self.map_bounds_z_max

                response = self.clear_bbx_service(min_pt, max_pt)
                if response:
                    success_count += 1
                    self.logger.info(f"Successfully cleared voxels above {max_height}m")
                else:
                    self.logger.warning(f"Failed to clear voxels above {max_height}m")

            if success_count > 0:
                self.logger.info(f"Height range clearing completed. Kept voxels in range [{min_height}, {max_height}]m")

                # Auto save map if enabled
                self.logger.info("Auto saving map after height clearing...")
                self.map_saver.save_map(save_3d=False)  # Only save 2D map for modifier

                return True
            else:
                self.logger.warning("No height clearing operations were performed")
                return False

        except rospy.ServiceException as e:
            self.logger.error(f"Service call failed: {e}")
            return False

    def auto_clear_callback(self, event):
        """
        Timer callback for automatic height clearing
        """
        rospy.logdebug("Performing automatic height clearing...")
        self.clear_height_range_outside(self.keep_height_min, self.keep_height_max)

    def clear_specific_bbox(self, min_pt, max_pt):
        """
        Clear voxels in a specific bounding box

        Args:
            min_pt (Point): Minimum point of bounding box
            max_pt (Point): Maximum point of bounding box

        Returns:
            bool: True if successful, False otherwise
        """
        try:
            self.logger.info(f"Clearing bounding box: "
                             f"min[{min_pt.x:.2f}, {min_pt.y:.2f}, {min_pt.z:.2f}] "
                             f"max[{max_pt.x:.2f}, {max_pt.y:.2f}, {max_pt.z:.2f}]")

            response = self.clear_bbx_service(min_pt, max_pt)
            if response:
                self.logger.info("Bounding box cleared successfully")
                return True
            else:
                self.logger.warning("Failed to clear bounding box")
                return False

        except rospy.ServiceException as e:
            self.logger.error(f"Service call failed: {e}")
            return False

    def run(self):
        """
        Main run loop
        """
        self.logger.info("Octomap Height Cleaner is running...")

        # Perform initial clearing
        self.logger.info("Performing initial height clearing...")
        self.clear_height_range_outside(self.keep_height_min, self.keep_height_max)

        # Keep the node running
        RosBridge.spin()


if __name__ == '__main__':
    try:
        modifier = OctomapModifier()
        modifier.run()
    except rospy.ROSInterruptException:
        print("Octomap Modifier shutting down...")
