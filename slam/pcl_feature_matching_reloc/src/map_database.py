#!/usr/bin/env python3
# Copyright 2025 Tencent. All rights reserved.
import os
import traceback
import numpy as np
import open3d as o3d
import torch

from embodied_perception.common.utils.colored_logger import ColoredLogger
from slam.third_party.pcl_feature_matching_utils.feature_matching_core import (
    generate_bev, generate_feat, load_pc_infer, imshow
)


class MapDatabase:
    def __init__(self, bev_type="occ",
                 device=torch.device("cpu"),
                 point_cloud_bounds=None,
                 debug_output_dir=None):
        """
        Initialize the map database.

        Args:
            bev_type: Type of BEV feature ("occ" or "feat")
            device: Torch device (Only CPU supported for now)
            point_cloud_bounds: Dict with 'x_bound', 'y_bound', 'z_bound' keys
            debug_output_dir: Directory to save debug visualization images
        """
        self.logger = ColoredLogger.get_logger(__name__)
        self.bev_type = bev_type
        self.map_point_cloud = None
        self.map_point_cloud_o3d = None
        self.map_bev_feature = None
        self.map_ring_feature = None
        self.map_tiring_feature = None
        self.map_pose = np.eye(4)
        self.map_file_path = None
        self.device = device
        self.point_cloud_bounds = point_cloud_bounds
        self.debug_output_dir = debug_output_dir
        self.logger.info(f"MapDatabase initialized with bev_type: {bev_type}")
        if point_cloud_bounds:
            self.logger.info(f"Point cloud bounds: {point_cloud_bounds}")
        if debug_output_dir:
            os.makedirs(debug_output_dir, exist_ok=True)
            self.logger.info(f"Debug output directory: {debug_output_dir}")

    def load_map(self, map_file_path):
        """
        Load a point-cloud map from disk,
        and pre-compute features.
        """
        self.logger.info(f"Loading map from: {map_file_path}")
        try:
            if not os.path.exists(map_file_path):
                self.logger.info(f"Map file does not exist: {map_file_path}")
                return False

            full_pc = np.asarray(o3d.io.read_point_cloud(map_file_path).points)

            pc_norm = self.normalize_pc(full_pc)

            pc_filtered, _ = load_pc_infer(pc_norm, point_cloud_bounds=self.point_cloud_bounds)

            self.logger.info(f"pc_filtered shape: {pc_filtered.shape}")

            self.map_point_cloud = pc_filtered.astype(np.float32)

            self.map_point_cloud_o3d = o3d.geometry.PointCloud()
            self.map_point_cloud_o3d.points = o3d.utility.Vector3dVector(
                self.map_point_cloud)

            self.map_bev_feature = generate_bev(pc_filtered, self.point_cloud_bounds, self.device)

            self.map_ring_feature, self.map_tiring_feature = generate_feat(
                self.map_bev_feature, self.device)

            if self.debug_output_dir:
                try:
                    self.logger.info("Saving map feature visualizations...")
                    imshow(self.map_bev_feature[0], os.path.join(self.debug_output_dir, 'map_bev.png'))
                    imshow(self.map_ring_feature[0], os.path.join(self.debug_output_dir, 'map_ring.png'))
                    imshow(self.map_tiring_feature[0], os.path.join(self.debug_output_dir, 'map_tiring.png'))
                    self.logger.info(f"Debug images saved to {self.debug_output_dir}")
                except Exception as e:  # pylint: disable=broad-except
                    self.logger.warning(f"Failed to save debug images: {str(e)}")
                    self.logger.debug(traceback.format_exc())

            self.map_file_path = map_file_path
            self.logger.info(f"Successfully loaded filtered map from {map_file_path}")
            return True

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Failed to load map {map_file_path}: {str(e)}")
            self.logger.error(traceback.format_exc())
            return False

    def normalize_pc(self, pc):
        """
        Ensure the point cloud is Nx3 and contiguous.
        """
        if pc.shape[1] > 3:
            pc = pc[:, :3]
        return pc
