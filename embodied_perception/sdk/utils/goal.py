import numpy as np
import open3d as o3d
import tf.transformations as tf
from embodied_perception.sdk.utils import constants
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.ros.ros_messages import RosMessages
from embodied_perception.sdk.ros.graph_json_parser import GraphJsonParser
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from scipy.spatial.transform import Rotation


def get_yaw_quaternion(quat):
    # [x, y, z, w]
    x, y, z, w = quat

    # 计算 yaw 角（绕Z轴的旋转）
    yaw = np.arctan2(2 * (w * z + x * y), 1 - 2 * (y**2 + z**2))

    # 生成仅含 yaw 的四元数（绕Z轴旋转）
    yaw_quat = Rotation.from_euler("z", yaw).as_quat()  # [x, y, z, w]

    return yaw_quat


def retrieve_goal_point_by_object_pointcloud(object_ids, graph_json, world_frame):
    logger = ColoredLogger.get_logger(__name__)
    if len(object_ids) == 0:
        logger.warning("Queried objects IDs are empty")
        return None
    object_id = object_ids[0]
    object_level_name = "object"
    view_level_name = "view"
    room_level_name = "room"
    floor_level_name = "floor"
    graph_parser = GraphJsonParser(
        object_level_name, view_level_name, room_level_name, floor_level_name
    )
    graph_parser(graph_json)
    position = None
    bbox3d = None
    pointcloud = None
    for level, level_nodes in graph_parser.graph_dict.items():
        if level != "object" and level != "room":
            continue

        if object_id in level_nodes:
            level_node = level_nodes[object_id]
            if "navigation_points" in level_node:
                goal_msg = RosMessages.PoseStamped()
                position = level_node["navigation_points"][0]["position"]
                goal_msg.header.frame_id = world_frame
                goal_msg.pose.position.x = position[0]
                goal_msg.pose.position.y = position[1]
                goal_msg.pose.position.z = position[2]
                rotation = level_node["navigation_points"][0]["rotation"]
                goal_msg.pose.orientation.x = rotation[0]
                goal_msg.pose.orientation.y = rotation[1]
                goal_msg.pose.orientation.z = rotation[2]
                goal_msg.pose.orientation.w = rotation[3]
                return goal_msg
            position = level_node["position"]
            bbox3d = level_node["bbox3d"]
            if len(level_node["pointcloud"]) == 0:
                logger.error(f"Object {object_id} has no pointcloud")
                return None
            pointcloud = np.asarray(level_node["pointcloud"])[:, :3]

    if position is None or bbox3d is None or pointcloud is None:
        logger.error(f"Object {object_id} not found in graph")
        return None

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(pointcloud)
    mean_point = find_mean_point_cloud(pcd)

    if mean_point is None:
        logger.error(f"Failed to find mean point for object {object_id}")
        return None
    logger.info(f"Mean point for object {object_id} at {position}: {mean_point}")

    goal_msg = RosMessages.PoseStamped()
    goal_msg.header.frame_id = world_frame
    goal_msg.pose.position.x = mean_point[0]
    goal_msg.pose.position.y = mean_point[1]
    goal_msg.pose.position.z = mean_point[2]
    goal_msg.pose.orientation.w = 1.0
    goal_msg.pose.orientation.x = 0.0
    goal_msg.pose.orientation.y = 0.0
    goal_msg.pose.orientation.z = 0.0

    return goal_msg


def get_navigation_goal_from_offline_graph(object_ids, graph_json, world_frame):
    logger = ColoredLogger.get_logger(__name__)
    if len(object_ids) == 0:
        logger.warning("Queried objects IDs are empty")
        return None
    object_id = object_ids[0]
    object_level_name = "object"
    view_level_name = "view"
    room_level_name = "room"
    floor_level_name = "floor"
    graph_parser = GraphJsonParser(
        object_level_name, view_level_name, room_level_name, floor_level_name
    )
    graph_parser(graph_json)

    for level, level_nodes in graph_parser.graph_dict.items():
        if level != "object" and level != "room":
            continue

        if object_id in level_nodes:
            level_node = level_nodes[object_id]
            if "navigation_points" in level_node:
                logger.info(
                    f"Found navigation point for object {object_id} with {level_node['navigation_points']}"
                )
                goal_msg = RosMessages.PoseStamped()
                position = level_node["navigation_points"][0]["position"]
                goal_msg.header.frame_id = world_frame
                goal_msg.pose.position.x = position[0]
                goal_msg.pose.position.y = position[1]
                goal_msg.pose.position.z = position[2]
                rotation = level_node["navigation_points"][0]["rotation"]
                goal_msg.pose.orientation.x = rotation[0]
                goal_msg.pose.orientation.y = rotation[1]
                goal_msg.pose.orientation.z = rotation[2]
                goal_msg.pose.orientation.w = rotation[3]
                return goal_msg
            else:
                logger.error(f"Object {object_id} has no navigation points")
                return None

    logger.error(f"Object {object_id} not found in graph")
    return None


def calculate_rotation_goal(listener, angle, world_frame, robot_frame):
    logger = ColoredLogger.get_logger(__name__)
    try:
        pose = get_pose(listener, world_frame, robot_frame)
        if pose is None:
            logger.error("Failed to get robot pose")
            return

        current_orientation = pose["orientation"]
        rotated_quat = rotate_quaternion(current_orientation, angle)

        goal_msg = RosMessages.PoseStamped()
        goal_msg.header.frame_id = world_frame
        goal_msg.pose.position.x = pose["position"][0]
        goal_msg.pose.position.y = pose["position"][1]
        goal_msg.pose.position.z = pose["position"][2]
        goal_msg.pose.orientation.x = rotated_quat[0]
        goal_msg.pose.orientation.y = rotated_quat[1]
        goal_msg.pose.orientation.z = rotated_quat[2]
        goal_msg.pose.orientation.w = rotated_quat[3]

        return goal_msg

    except Exception as e:  # pylint: disable=broad-except
        logger.error(f"Error publishing rotation command: {e}")


def calculate_navigation_goal(
    listener,
    angle,
    relative_position,
    world_frame,
    camera_frame,
    robot_frame,
    hand_distance=0.8,
):
    logger = ColoredLogger.get_logger(__name__)
    try:
        # Get robot pose in world frame
        camera_pose = get_pose(listener, world_frame, camera_frame)
        robot_pose = get_pose(listener, world_frame, robot_frame)
        if camera_pose is None:
            logger.error("Failed to get camera pose")
            return None
        if robot_pose is None:
            logger.error("Failed to get robot pose")
            return None

        # Convert relative position from camera frame to world frame
        camera_rotation_matrix = tf.quaternion_matrix(camera_pose["orientation"])[
            :3, :3
        ]
        world_relative_position = np.dot(camera_rotation_matrix, relative_position)
        world_position = robot_pose["position"] + world_relative_position
        total_distance = np.linalg.norm(world_position - robot_pose["position"])
        alpha = (total_distance - hand_distance) / total_distance
        # Compute interpolated position between robot and world_position
        # alpha=0: at robot, alpha=1: at world_position
        final_position = (1 - alpha) * robot_pose["position"] + alpha * world_position

        # Calculate new orientation
        current_orientation = robot_pose["orientation"]
        rotated_quat = rotate_quaternion(current_orientation, angle)

        # Create goal message
        goal_msg = RosMessages.PoseStamped()
        goal_msg.header.frame_id = world_frame
        goal_msg.pose.position.x = final_position[0]
        goal_msg.pose.position.y = final_position[1]
        goal_msg.pose.position.z = final_position[2]
        goal_msg.pose.orientation.x = rotated_quat[0]
        goal_msg.pose.orientation.y = rotated_quat[1]
        goal_msg.pose.orientation.z = rotated_quat[2]
        goal_msg.pose.orientation.w = rotated_quat[3]

        return goal_msg

    except Exception as e:  # pylint: disable=broad-except
        logger.error(f"Error calculating navigation goal: {e}")
        return None


def ego2d_to_3d(target_point, depth_image):
    center_x, center_y = target_point.split(",")
    center_x = int(center_x)
    center_y = int(center_y)
    angle = np.arctan((center_x - constants.CX) / constants.FX)

    if depth_image is not None:
        z = depth_image[center_y, center_x] / 1000.0
        x = (center_x - constants.CX) * z / constants.FX
        y = (center_y - constants.CY) * z / constants.FY
        position = (x, y, z)
    else:
        position = None
    return True, angle, position


def get_pose(listener, world_frame, robot_frame):

    pose = None
    try:
        # Get transform matrix from world to camera_color
        (trans, rot) = RosBridge.lookup_transform(
            listener,
            world_frame,  # target frame
            robot_frame,  # source frame
            RosBridge.get_time(),
            timeout=1,
        )
        pose = {
            "position": np.array([trans[0], trans[1], trans[2]]),
            "orientation": np.array([rot[0], rot[1], rot[2], rot[3]]),
        }
    except RosBridge.get_tf_exceptions() as e:
        RosBridge.log_warn(f"TF lookup failed: {str(e)}", None)
        RosBridge.sleep(0.01)

    return pose


def rotate_quaternion(quat, angle):
    """
    辅助函数: 旋转四元数
    :param quat: 原始四元数 (w,x,y,z)
    :param angle: 旋转角度（弧度）
    :return: 旋转后的四元数
    """
    # 创建绕Z轴旋转的四元数（假设机器人在平面旋转）
    rotation_quat = tf.quaternion_about_axis(angle, (0, 0, 1))

    new_quat = tf.quaternion_multiply(rotation_quat, quat)
    new_quat = get_yaw_quaternion(new_quat)
    return new_quat


def find_nearest_point_cloud(object_point_cloud, target_point):
    logger = ColoredLogger.get_logger(__name__)
    nearest_point = None
    if len(object_point_cloud.points) == 0:
        logger.error("Error: point cloud is empty, no nearest point")
        return nearest_point
    try:
        kdtree = o3d.geometry.KDTreeFlann(object_point_cloud)
        [_, idx, _] = kdtree.search_knn_vector_3d(target_point, 1)
        nearest_point = np.asarray(object_point_cloud.points)[idx[0]]
    except Exception as e:  # pylint: disable=broad-except
        logger.error(f"Error: KDTree search failed: {e}")
    return nearest_point


def find_mean_point_cloud(point_cloud):
    logger = ColoredLogger.get_logger(__name__)
    mean_point = None
    if len(point_cloud.points) == 0:
        logger.error("Error: point cloud is empty, no mean point")
        return mean_point
    try:
        mean_point = np.mean(np.asarray(point_cloud.points), axis=0)
    except Exception as e:  # pylint: disable=broad-except
        logger.error(f"Error: mean point calculation failed: {e}")
    return mean_point


if __name__ == "__main__":
    import sys

    logger = ColoredLogger.get_logger(__name__)

    from embodied_perception.common.utils.json_loader import JsonLoader

    JSON_FILE = "***"
    if len(sys.argv) == 2:
        JSON_FILE = sys.argv[1]

    # Deserialize the the JSON file to a hierarchical graph
    try:
        json_data = JsonLoader().load(JSON_FILE)
    except Exception as e:
        logger.error(f"Error loading JSON data: {str(e)}")
        raise

    retrieve_goal_point_by_object_pointcloud(["stool_e30b"], json_data, "test")
