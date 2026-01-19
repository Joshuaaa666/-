#!/usr/bin/env python3
# Copyright 2025 Tencent. All rights reserved.
import os
import traceback
import numpy as np
import torch
import sensor_msgs.point_cloud2 as pc2

from embodied_perception.common.utils.colored_logger import ColoredLogger
from slam.third_party.pcl_feature_matching_utils.feature_matching_core import (
    generate_bev, rotate_bev, solve_translation, fast_corr, generate_feat, load_pc_infer,
    xyz_ypr2m, fast_gicp_small, imshow, config as cfg
)
from slam.pcl_feature_matching_reloc.src.map_database import MapDatabase


class PclFeatureMatchingReloc:
    def __init__(self, map_database: MapDatabase, bev_type="occ",
                 device=torch.device("cpu"), icp_max_distance=1.0,
                 point_cloud_bounds=None, debug_output_dir=None):
        """
        Initialize the PclFeatureMatchingReloc module.

        Args:
            map_database: MapDatabase instance
            bev_type: Type of BEV feature ("occ" or "feat")
            device: Torch device (Only CPU supported for now)
            icp_max_distance: Maximum distance for ICP correspondence
            point_cloud_bounds: Dict with 'x_bound', 'y_bound', 'z_bound' keys
            debug_output_dir: Directory to save debug visualization images
        """
        self.logger = ColoredLogger.get_logger(__name__)
        self.map_database = map_database
        self.bev_type = bev_type
        self.icp_max_distance = icp_max_distance
        self.device = device
        self.point_cloud_bounds = point_cloud_bounds if point_cloud_bounds else cfg.point_cloud
        self.debug_output_dir = debug_output_dir

        self.query_count = 0
        self.logger.info("PclFeatureMatchingReloc algorithm instance created")
        self.logger.info(f"Using point cloud bounds: {self.point_cloud_bounds}")
        if debug_output_dir:
            os.makedirs(debug_output_dir, exist_ok=True)
            self.logger.info(f"Debug output directory: {debug_output_dir}")

    def process_point_cloud(self, msg):
        """
        Process a point cloud.
        convert cloud -> features -> pose.
        """
        self.query_count += 1

        try:
            query_pc = self.pc2_msg_to_array(msg)

            query_pc, _ = load_pc_infer(query_pc, point_cloud_bounds=self.point_cloud_bounds)

            self.logger.info(f"query_pc shape: {query_pc.shape}")

            query_bev = generate_bev(query_pc, self.point_cloud_bounds, self.device)

            query_ring, query_tiring = generate_feat(query_bev, self.device)

            if self.debug_output_dir:
                try:
                    self.logger.info("Saving query feature visualizations...")
                    query_prefix = f"query_{self.query_count:04d}"

                    imshow(query_bev[0], os.path.join(self.debug_output_dir, f'{query_prefix}_bev.png'))
                    imshow(query_ring[0], os.path.join(self.debug_output_dir, f'{query_prefix}_ring.png'))
                    imshow(query_tiring[0], os.path.join(self.debug_output_dir, f'{query_prefix}_tiring.png'))
                    self.logger.info(f"Query debug images saved with prefix {query_prefix}")
                except Exception as e:  # pylint: disable=broad-except
                    self.logger.warning(f"Failed to save query debug images: {str(e)}")
                    self.logger.debug(traceback.format_exc())

            self.logger.info("Estimating pose...")
            result = self.estimate_pose(query_pc, query_bev, query_tiring)

            if result is not None:
                estimated_pose = result
                return estimated_pose
            else:
                self.logger.info("Failed to estimate pose")
                return None
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Error in process_point_cloud: {str(e)}")

            self.logger.error(traceback.format_exc())
            return None

    def estimate_pose(self, query_pc, query_bev, query_tiring):
        """
        Match features and return best distance + yaw.
        """
        try:
            _, angle_matched = fast_corr(
                query_tiring, self.map_database.map_tiring_feature
            )

            is_success, estimated_pose = self.refine_pose(
                query_pc, query_bev, angle_matched)

            if is_success and estimated_pose.shape == (4, 4):
                return estimated_pose
            else:
                self.logger.error(
                    "Error: refine_pose returned invalid shape: "
                )
                return None
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Error in estimate_pose: {str(e)}")

            self.logger.error(traceback.format_exc())
            return None

    def refine_pose(self, query_pc, query_bev, angle_matched):
        """
        Rotate BEV, solve translation, optionally refine with GICP.
        """
        try:
            ang_res = 2 * np.pi / cfg.num_ring
            angle_matched_extra = angle_matched - cfg.num_ring // 2
            angle_matched_rad = angle_matched * ang_res
            angle_matched_extra_rad = angle_matched_extra * ang_res

            bev_rotated = rotate_bev(query_bev, angle_matched_rad)
            bev_rotated_extra = rotate_bev(query_bev, angle_matched_extra_rad)

            if self.debug_output_dir:
                try:
                    query_prefix = f"query_{self.query_count:04d}"
                    imshow(bev_rotated[0], os.path.join(self.debug_output_dir, f'{query_prefix}_bev_rotated.png'))
                    imshow(bev_rotated_extra[0], os.path.join(self.debug_output_dir,
                                                              f'{query_prefix}_bev_rotated_extra.png'))
                    self.logger.info("Rotated BEV debug images saved")
                except Exception as e:  # pylint: disable=broad-except
                    self.logger.warning(f"Failed to save rotated BEV debug images: {str(e)}")
                    self.logger.debug(traceback.format_exc())

            x, y, error = solve_translation(
                bev_rotated, self.map_database.map_bev_feature
            )
            x_extra, y_extra, error_extra = solve_translation(
                bev_rotated_extra, self.map_database.map_bev_feature
            )

            if error < error_extra:
                trans_x, trans_y, rot_yaw = x, y, angle_matched_rad
            else:
                trans_x, trans_y, rot_yaw = (x_extra, y_extra,
                                             angle_matched_extra_rad)

            init_pose = xyz_ypr2m(
                trans_x / cfg.num_sector
                * (self.point_cloud_bounds["x_bound"][1]
                   - self.point_cloud_bounds["x_bound"][0]),
                trans_y / cfg.num_ring
                * (self.point_cloud_bounds["y_bound"][1]
                   - self.point_cloud_bounds["y_bound"][0]),
                0, rot_yaw, 0, 0)

            try:
                _, refined_pose = fast_gicp_small(
                    query_pc,
                    self.map_database.map_point_cloud,
                    max_correspondence_distance=self.icp_max_distance,
                    init_pose=init_pose,
                )
                dx, dy = refined_pose[0, 3], refined_pose[1, 3]
                distance = np.sqrt(dx**2 + dy**2)
                yaw = np.arctan2(refined_pose[1, 0], refined_pose[0, 0])
                self.logger.info(f"Refined distance: {distance:.3f} m")
                self.logger.info(f"Refined yaw: {np.degrees(yaw):.2f} deg")
                return True, refined_pose

            except Exception as e:  # pylint: disable=broad-except
                self.logger.error(f"Fast GICP refinement failed: {str(e)}")
                return False, init_pose
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Error in refine_pose: {str(e)}")
            self.logger.error(traceback.format_exc())
            return False, np.eye(4)

    def pc2_msg_to_array(self, msg):
        """
        Convert ROS PointCloud2 message to Nx3 numpy array.
        """
        try:
            points_gen = pc2.read_points(msg, field_names=("x", "y", "z"),
                                         skip_nans=True)

            points_list = list(points_gen)
            if len(points_list) < 10:
                raise ValueError(f"Too few valid points: {len(points_list)}")

            points = np.array(points_list, dtype=np.float32)

            if not points.flags.c_contiguous:
                points = np.ascontiguousarray(points)

            return points

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Failed to convert PointCloud2 to array: {str(e)}")
            raise
