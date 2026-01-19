#!/usr/bin/env python3
# Copyright 2025 Tencent. All rights reserved.
import os
import sys
import traceback
import rospy
import yaml
import torch
import numpy as np

from sensor_msgs.msg import PointCloud2
from geometry_msgs.msg import Pose, Point, Quaternion
from nav_msgs.msg import Odometry
from tf.transformations import quaternion_from_matrix

from embodied_perception.common.utils.colored_logger import ColoredLogger
from slam.pcl_feature_matching_reloc.src.map_database import MapDatabase
from slam.pcl_feature_matching_reloc.src.pcl_feature_matching_reloc import PclFeatureMatchingReloc


class PclFeatureMatchingRelocNode:
    def __init__(self, config_file, offline_pcd_file):
        self.logger = ColoredLogger.get_logger(__name__)
        self.logger.info("PclFeatureMatchingRelocNode starting...")

        if not os.path.exists(config_file):
            self.logger.error("Check the required config_file path.")
            sys.exit(1)
        with open(config_file, 'r') as f:
            cfg = yaml.safe_load(f)

        self.point_cloud_topic = cfg.get("point_cloud_topic",
                                         "/xman/point_cloud_init")
        bev_type = cfg.get("bev_type", "occ")
        use_gpu = cfg.get("use_gpu", True)
        icp_max_dist = cfg.get("icp_max_distance", 1.0)

        point_cloud_bounds = cfg.get("point_cloud", {
            'x_bound': [-70.0, 70.0],
            'y_bound': [-70.0, 70.0],
            'z_bound': [-2.0, 20.0]
        })

        self.logger.info("[PclFeatureMatchingRelocNode] 读取参数:")
        self.logger.info(f"  point_cloud_topic : {self.point_cloud_topic}")
        self.logger.info(f"  map_file_path     : {offline_pcd_file}")
        self.logger.info(f"  bev_type          : {bev_type}")
        self.logger.info(f"  use_gpu           : {use_gpu}")
        self.logger.info(f"  icp_max_distance  : {icp_max_dist:.2f} m")
        self.logger.info(f"  point_cloud_bounds: {point_cloud_bounds}")

        device = torch.device("cpu")
        self.logger.info(f"  device            : {device}")
        self.map_db = MapDatabase(bev_type=bev_type,
                                  device=device,
                                  point_cloud_bounds=point_cloud_bounds)
        if not self.map_db.load_map(offline_pcd_file):
            self.logger.error("Load map failed, please check the offline_pcd_file.")
            sys.exit(1)
        self.reloc_handler = PclFeatureMatchingReloc(self.map_db, bev_type=bev_type,
                                                     icp_max_distance=icp_max_dist,
                                                     device=device,
                                                     point_cloud_bounds=point_cloud_bounds)

        self.pc_sub = rospy.Subscriber(self.point_cloud_topic, PointCloud2,
                                       self.pointcloud_callback, queue_size=1)
        self.pose_pub = rospy.Publisher("/reloc_init_pose", Odometry, queue_size=1)

        self.logger.info("PclFeatureMatchingRelocNode initialized.")

    def pointcloud_callback(self, msg):
        try:
            pose = self.reloc_handler.process_point_cloud(msg)
            if pose is not None:
                self.publish_pose(pose, msg.header)
            else:
                rospy.logwarn("reloc failed.")
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(
                f"pointcloud_callback exception: \
                 {str(e)}\n{traceback.format_exc()}"
            )

    def publish_pose(self, pose, msg_header):
        """
        Publish pose to SLAM.
        """
        assert pose.shape == (4, 4), "T must be 4×4 transformation matrix"

        trans = pose[:3, 3]
        quat = quaternion_from_matrix(pose)

        odom = Odometry()
        odom.header = msg_header
        odom.header.frame_id = "map"
        odom.child_frame_id = msg_header.frame_id

        odom.pose.pose = Pose(Point(*trans), Quaternion(*quat))
        odom.pose.covariance = np.diag([0.1] * 6).ravel().tolist()

        self.pose_pub.publish(odom)


if __name__ == "__main__":
    rospy.init_node("pcl_feature_matching_reloc_node")
    config_path = rospy.get_param("~config_file", "")
    offline_pcd_file = rospy.get_param("~offline_pcd_file", "")
    try:
        node = PclFeatureMatchingRelocNode(config_path, offline_pcd_file)
        rospy.spin()
    except rospy.ROSInterruptException:
        pass
