#!/usr/bin/env python3

# Copyright 2025 Tencent. All rights reserved.

import datetime
import queue
import copy
import os
import threading
import time
import json
import rospy
from cv_bridge import CvBridge

from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.ros.ros_messages import RosMessages
from embodied_perception.sdk.ros.ros_messages import RosServices
from embodied_perception.sdk.ros.graph_visualizer import GraphVisualizer
from embodied_perception.common.utils.json_saver import JsonSaver
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.utils.goal import retrieve_goal_point_by_object_pointcloud
from embodied_perception.common.utils.data_pack import decode_graph
from embodied_perception.sdk.utils.config_loader import ConfigLoader
from embodied_perception.sdk.utils.goal import (
    calculate_rotation_goal,
    calculate_navigation_goal,
    ego2d_to_3d,
)
from embodied_perception.sdk.utils.verify_time import verify_system_time


class WorkFlow:
    def __init__(self, ros_node, stop_handler, client_config):
        """
        Initializes workflow based on client config file.
        """
        self.log_func = None
        self.ros_node = ros_node
        self.stop_handler = stop_handler
        self.client_config = client_config
        self.graph_json = None
        self.graph_lock = threading.Lock()
        self.object_ids = []
        self.display_image_func = None
        self.world_frame = client_config["world_frame"]
        self.robot_frame = client_config["robot_frame"]
        self.camera_frame = client_config["rgb_camera_frame"]
        self.logger = ColoredLogger.get_logger(__name__)
        self.graph_visualizer = GraphVisualizer(self.ros_node)
        self.query_service = None
        self.navigation_success = False
        self.bridge = CvBridge()
        self.face_detector = None
        self.current_goal_id = None
        assert verify_system_time() is True
        if client_config["enable_face_detection"] is True:
            self.face_detector = DeepfaceDetection()
            self._log("Init Face detector successfully")

        # Initialize AudioManager for TTS
        self._log("Init AudioManager for TTS successfully")
        self.current_image = None
        self.current_depth_image = None
        self.has_perception = RosBridge.get_param("~has_perception")
        self.has_planning = RosBridge.get_param("~has_planning")
        self.tf_listener = RosBridge.create_tf_listener(self.ros_node)
        assert self.has_perception is True or self.has_planning is True
        if self.has_perception is False:
            # Get scene path from rosparam
            scene_name = RosBridge.get_param("~scene_name")
            scene_cache_dir = RosBridge.get_param("~scene_cache_dir")
            assert scene_name is not None and scene_name != ""
            assert scene_cache_dir is not None and scene_cache_dir != ""
            offline_graph_path = os.path.join(
                scene_cache_dir, f"{scene_name}", "navigation_points_graph.json"
            )
            if (
                offline_graph_path == ""
                or offline_graph_path is None
                or not os.path.exists(offline_graph_path)
            ):
                self._log(
                    "Path to offline hierarchical graph must be correctly specified "
                    f"when perception service is not launched: {offline_graph_path}",
                    "error",
                )
                exit(1)
            import json

            with open(offline_graph_path, "r") as file:
                self.graph_json = json.load(file)
        else:
            RosBridge.create_service(
                node=self.ros_node,
                service_name="perception/query_object_pose",
                service_type=RosServices.QueryObjectPose,
                handler=self._query_object_pose_service_callback,
            )
            RosBridge.wait_for_service(self.ros_node, "perception/query")
            # Create service proxy
            self.query_service = RosBridge.create_service_proxy(
                self.ros_node,
                service_name="perception/query",
                service_type=RosServices.QueryPerception,
            )
        if self.has_planning:
            RosBridge.create_subscription(
                self.ros_node,
                "perception/planning/human_interact_callback",
                RosMessages.HumanInteract,
                self._planning_human_interact_callback_callback,
                queue_size=10,
            )
            RosBridge.create_subscription(
                self.ros_node,
                "perception/planning/actions_callback",
                RosMessages.PlanningActions,
                self._planning_actions_callback_callback,
                queue_size=10,
            )

            self.planning_human_interact_pub = RosBridge.create_publisher(
                self.ros_node,
                msg_type=RosMessages.HumanInteract,
                topic="perception/planning/human_interact",
                queue_size=10,
            )
            self.planning_action_feed_back_pub = RosBridge.create_publisher(
                self.ros_node,
                msg_type=RosMessages.PlanningActionFeedBack,
                topic="perception/planning/action_feed_back",
                queue_size=1,
            )
            RosBridge.create_subscription(
                self.ros_node,
                "/move_base/result",
                RosMessages.MoveBaseActionResult,
                self._goal_state_callback,
                queue_size=10,
            )
            self.high_level_action_pub = RosBridge.create_publisher(
                self.ros_node,
                msg_type=RosMessages.RobotActionRequest,
                topic="/robot/highlevel_cmd",
                queue_size=10,
            )
            self.action_queue = queue.Queue(maxsize=10)
            self._high_level_action_pub_thread = threading.Thread(
                target=self._high_level_action_publish_loop
            )
            self._high_level_action_pub_thread.start()

        self.goal_pub = RosBridge.create_publisher(
            self.ros_node,
            msg_type=RosMessages.PoseStamped,
            topic="/move_base_simple/goal",
            queue_size=10,
        )

        RosBridge.create_subscription(
            self.ros_node,
            "perception/rgbd_images",
            RosMessages.KinectImages,
            self._image_callback,
            queue_size=1,
        )

    def _high_level_action_publish_loop(self):
        while not RosBridge.should_exit(self.stop_handler):
            try:
                action = self.action_queue.get(timeout=1)
                self.high_level_action_pub.publish(action)
                self.action_queue.task_done()
                feedback_msg = RosMessages.PlanningActionFeedBack()
                feedback_msg.status = 0
                self.planning_action_feed_back_pub.publish(feedback_msg)
                self._log(f"High level action published")
                # Sleep for 2 seconds before next action
                time.sleep(2)
            except queue.Empty:
                continue
            except Exception as e:  # pylint: disable=broad-except
                self._log(f"Error publishing high level action: {e}", "error")
                continue

    def _image_callback(self, msg):
        """
        Decodes and displays image.
        """
        color_img = self.bridge.compressed_imgmsg_to_cv2(msg.color_image)
        self.current_image = color_img.copy()
        if len(msg.depth_image.data) > 0:
            depth_img = self.bridge.compressed_imgmsg_to_cv2(msg.depth_image)
            self.current_depth_image = depth_img.copy()
        if self.display_image_func is not None:
            self.display_image_func(color_img.copy())

    def _goal_state_callback(self, msg):
        # Status codes:
        # PENDING         = 0   # The goal has yet to be processed
        # ACTIVE          = 1   # The goal is currently being processed
        # PREEMPTED       = 2   # The goal was preempted by another goal
        # SUCCEEDED       = 3   # The goal was achieved successfully
        # ABORTED         = 4   # The goal was aborted due to failure
        # REJECTED        = 5   # The goal was rejected without being processed
        # PREEMPTING      = 6   # The goal is being preempted by a new goal
        # RECALLING       = 7   # The goal is being recalled
        # RECALLED        = 8   # The goal was recalled before completion
        # LOST           = 9   # The goal was lost during execution
        feedback_msg = RosMessages.PlanningActionFeedBack()
        if msg.status.status == 3:
            feedback_msg.status = 0
            if self.current_goal_id is not None:
                feedback_msg.stand_nav_point_id = self.current_goal_id
                self.current_goal_id = None
            else:
                self._log(f"current_goal_id is None", "error")
            self.planning_action_feed_back_pub.publish(feedback_msg)
            # reset navigation success
            self.navigation_success = True
            self._log(f"navigation state: {self.navigation_success}")

        elif msg.status.status == 4:
            feedback_msg.status = -1
            self.planning_action_feed_back_pub.publish(feedback_msg)

    def _planning_human_interact_callback_callback(self, msg):
        """
        Handles the service callback for the planning human interact service.
        User can re-implement this callback to handle the planning actions response.
        """
        text_prompt = json.loads(msg.text_prompt)
        self._log(f"Human interact response: \n{text_prompt}")

    def _planning_actions_callback_callback(self, msg):
        """
        Handles the service callback for the planning actions service.
        User can re-implement this callback to handle the planning actions response.
        """
        self._log(f"Received actions: {msg}")
        rotation_actions = {
            "look_left_vqa": 1.57,
            "look_right_vqa": -1.57,
            "look_backward_vqa": 3.14,
        }
        robot_actions_mapping = {
            "two_hand_kiss": 22,
            "left_kiss": 23,
            "right_kiss": 24,
            "hands_up": 25,
            "clap": 26,
            "high_five": 27,
            "hug": 6,
            "right_heart": 29,
            "reject": 30,
            "right_hand_up": 31,
            "x_ray": 32,
            "face_wave": 33,
            "high_wave": 27,
            "shake_hand": 2,
            "handshake": 2,
        }
        for action in msg.actions:
            self._log(f"Received action: {action.type} {action.argument}")
            if (
                action.type.lower() == "navigate"
                or action.type.lower() == "find_object"
            ):
                self._log(f"Navigate to goal, object id: {action.argument}")
                if self._publish_goal(object_ids=[action.argument]) is False:
                    self._log("Failed to publish goal")
                    return
                self._log("Goal published!")
            elif action.type.lower() in rotation_actions:
                self._log(f"Rotate and VQA, object id: {action.argument}")
                angle = rotation_actions[action.type.lower()]
                direction = action.type.lower().split("_")[1]
                self._log(f"Turn {direction}!")
                self._cancel_last_goal()
                goal_msg = calculate_rotation_goal(
                    self.tf_listener, angle, self.world_frame, self.robot_frame
                )
                self.goal_pub.publish(goal_msg)
            elif action.type.lower() == "face_detect":
                if self.face_detector is None:
                    self._log("Face detection is not enabled")
                    return
                self._log(f"Navigate to the face of {action.argument}")
                self.navigation_success = False
                self._track_face(action.argument)
                # wait for navigation success and send shake hand
                start_time = time.time()
                timeout_duration = 6
                while (
                    not self.navigation_success
                    and (time.time() - start_time) < timeout_duration
                ):
                    time.sleep(0.1)
                if self.navigation_success:
                    action = RosMessages.RobotActionRequest()
                    action.cmd_id = 2
                    action.cmd_param = 0
                    try:
                        self.action_queue.put(action, block=False)
                        self._log(f"High level action enqueued {action.type.lower()}")
                    except queue.Full:
                        self._log("Action queue is full, dropping action")
                    except Exception as e:  # pylint: disable=broad-except
                        self._log(f"Error pushing action to queue: {e}")
                else:
                    self._log(
                        f"Face tracking rotation timeout after {timeout_duration} seconds"
                    )
            elif action.type.lower() == "navigation_ego_uv":
                self._log(f"Navigate to the {action.argument} of ego")
                self.navigation_success = False
                self._track_ego_uv(action.argument)
                # wait for navigation success and send shake hand
                start_time = time.time()
                timeout_duration = 10
                while (
                    not self.navigation_success
                    and (time.time() - start_time) < timeout_duration
                ):
                    time.sleep(0.1)
                if self.navigation_success:
                    self._log(f"navigation success")
                else:
                    self._log(f"navigation fail")
            elif action.type.lower() in robot_actions_mapping:
                msg = RosMessages.RobotActionRequest()
                msg.cmd_id = robot_actions_mapping[action.type.lower()]
                msg.cmd_param = 0
                try:
                    self.action_queue.put(msg, block=False)
                    self._log(f"High level action enqueued {action.type.lower()}")
                except queue.Full:
                    self._log("Action queue is full, dropping action")
                except Exception as e:  # pylint: disable=broad-except
                    self._log(f"Error pushing action to queue: {e}")
            else:
                self._log(f"Not supported action: {action.type}")

    def _track_face(self, target_name, only_rotation=False):
        if self.current_image is None:
            self._log("No image to track")
            return
        if self.current_depth_image is None:
            self._log("No depth image to track")
            return
        try:
            found, angle, relative_position = self.face_detector.find_person(
                self.current_image, target_name, self.current_depth_image
            )
            if found:
                self._log(
                    f"Found the face of {target_name}, angle offset: {angle:.3f} rad ({angle*57.3:.1f} deg)"
                )
                self._cancel_last_goal()
                goal_msg = calculate_navigation_goal(
                    self.tf_listener,
                    -angle,
                    relative_position,
                    self.world_frame,
                    self.camera_frame,
                    self.robot_frame,
                )
                # goal_msg = calculate_rotation_goal(-angle, self.world_frame, self.robot_frame)
                self.goal_pub.publish(goal_msg)
            else:
                self._log(f"Failed to find the face of {target_name}")
        except Exception as e:  # pylint: disable=broad-except
            self._log(f"Error tracking face: {e}")

    def _track_ego_uv(self, target_point):
        if self.current_depth_image is None:
            self._log("No depth image to track")
            return
        try:
            found, angle, relative_position = ego2d_to_3d(
                target_point, self.current_depth_image
            )
            if found:
                self._log(
                    f"Found the location of {target_point}, angle offset: {angle:.3f} rad ({angle*57.3:.1f} deg)"
                )
                self._cancel_last_goal()
                goal_msg = calculate_navigation_goal(
                    self.tf_listener,
                    -angle,
                    relative_position,
                    self.world_frame,
                    self.camera_frame,
                    self.robot_frame,
                    hand_distance=0,
                )
                # goal_msg = calculate_rotation_goal(-angle, self.world_frame, self.robot_frame)
                self.goal_pub.publish(goal_msg)
            else:
                self._log(f"Failed to find the location of {target_point}")
        except Exception as e:  # pylint: disable=broad-except
            self._log(f"Error find location: {e}")

    def set_log_func(self, log_func):
        self.log_func = log_func

    def set_display_func(self, display_func):
        self.display_image_func = display_func

    def _publish_goal(self, object_ids=None, graph_json=None):
        """
        Publishes a PoseStamped goal message based on the current object IDs and graph.
        """
        if graph_json is None:
            graph_json = self.get_graph_json()
        if object_ids is None:
            object_ids = self.get_object_ids()
        if object_ids is None or len(object_ids) == 0:
            self._log("Empty object ids")
            return False
        if graph_json is None:
            self._log("Empty graph")
            return False
        goal_msg = retrieve_goal_point_by_object_pointcloud(
            object_ids, graph_json, self.world_frame
        )
        if goal_msg is None:
            self._log("Failed to get goal")
            return False

        # cancel current goal
        self._cancel_last_goal()
        self._log(f"Current goal id: {object_ids[0]}")
        self.current_goal_id = object_ids[0]

        # Publishes goal
        self.goal_pub.publish(goal_msg)
        return True

    def _cancel_last_goal(self):
        try:
            from actionlib_msgs.msg import GoalID

            # construct cancel goal publisher if not exists
            if not hasattr(self, "cancel_goal_pub"):
                self.cancel_goal_pub = RosBridge.create_publisher(
                    self.ros_node,
                    msg_type=GoalID,
                    topic="/move_base/cancel",
                    queue_size=1,
                )

            # construct empty GoalID message to cancel current goal
            cancel_msg = GoalID()
            cancel_msg.id = ""  # empty string means cancel all goals

            # publish cancel message
            self.cancel_goal_pub.publish(cancel_msg)
            self._log("Cancelled last navigation goal")

        except Exception as e:  # pylint: disable=broad-except
            self._log(f"Error cancelling goal: {e}")

    def query(self, text_prompt, enable_pointcloud):
        """
        Queries the perception model with the specified text prompt.
        """
        # Prepare request
        req = RosServices.QueryPerceptionRequest()
        req.text_prompt = text_prompt
        req.enable_pointcloud = enable_pointcloud
        answer = ""
        query_full_graph = False
        if text_prompt == "":
            query_full_graph = True
        else:
            self._log(f"Text prompt: {text_prompt}")
        # TODO(victorscsu): Support image prompt

        if self.has_perception is False:
            self._log(
                f"Perception node is not launched, query graph has no effect", "warning"
            )
            self.graph_visualizer.visualize_graph(self.graph_json, self.object_ids)
            return True, answer
        response = RosBridge.call_service(self.query_service, req, self.ros_node)
        if response.status != 0:
            self._log(f"Query service call failed")
            return False, answer
        graph_json = decode_graph(
            response.graph, response.pcd, decode_pcl=enable_pointcloud
        )
        object_ids = response.object_ids
        self._cache_query_results(graph_json, object_ids)
        answer = response.response_text
        if not query_full_graph:
            self._log(f"Model response: {response.response_text}")
            self._log(f"Object IDs: {object_ids}\n")
        return True, answer

    def _cache_query_results(self, graph_json, object_ids, visualize=True):
        with self.graph_lock:
            # TODO(victorscsu): Queried objects should be placed in the ["graph"]["nodes"]
            self.object_ids = object_ids
            self.graph_json = graph_json
            if visualize and len(self.graph_json) > 0:
                self.graph_visualizer.visualize_graph(self.graph_json, self.object_ids)

    def _query_object_pose_service_callback(self, req, response=None):
        ret, answer = self.query(text_prompt=req.text_prompt, enable_pointcloud=True)
        if response is None:
            response = RosServices.QueryObjectPoseResponse()
        response.status = -1
        if not ret:
            self._log("Query failed")
            return response
        response.status = 0
        response.response_text = answer
        with self.graph_lock:
            object_ids = copy.deepcopy(self.object_ids)
            graph_json = copy.deepcopy(self.graph_json)
            if len(object_ids) == 0:
                self._log("Empty object ids")
                return response
        if graph_json is None:
            self._log("Empty graph")
            return response
        goal_msg = retrieve_goal_point_by_object_pointcloud(
            object_ids, graph_json, self.world_frame
        )
        if goal_msg is None:
            self._log("Failed to get goal")
            return response
        self._visualize_graph()
        response.pose = goal_msg
        response.status = 0
        response.response_text = answer
        return response

    def plan(self, text_prompt):
        """
        Calls the planning model with the given text prompt.
        """
        # Prepare request
        msg = RosMessages.HumanInteract()
        msg.text_prompt = text_prompt
        if text_prompt == "":
            return
        self._log(f"Text prompt: {text_prompt}")
        # Response is not used
        self.planning_human_interact_pub.publish(msg)
        return

    def save_graph(self):
        """
        Saves the current graph to a JSON file.
        """
        if self.graph_json is None:
            self._log("Error: No graph data to save")
            return

        try:
            # Generate a filename with current timestamp
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            file_name = f"hierarchical_graph_{timestamp}.json"

            with self.graph_lock:
                # Serialize the `graph_json` and save to a JSON file
                try:
                    JsonSaver().save(self.graph_json, file_name=file_name)
                except Exception as e:  # pylint: disable=broad-except
                    self._log(f"Error saving JSON data: {str(e)}")

            # Update the GUI with success message
            self._log(f"Graph saved to: {os.path.abspath(file_name)}")
        except Exception as e:  # pylint: disable=broad-except
            # Update the GUI with error message in case of failure
            self._log(f"Save failed: {str(e)}")

    def visualize_graph(self):
        """
        Sends visualization topic.
        """
        with self.graph_lock:
            if self.graph_json is not None:
                self.graph_visualizer.visualize_graph(self.graph_json, self.object_ids)

    def _log(self, content, level="info"):
        if self.log_func is not None:
            self.log_func(content, level)
        if level == "info":
            self.logger.info(content)
        elif level == "warning":
            self.logger.warning(content)
        elif level == "error":
            self.logger.error(content)

    def get_graph_json(self):
        with self.graph_lock:
            return copy.deepcopy(self.graph_json)

    def get_object_ids(self):
        with self.graph_lock:
            return copy.deepcopy(self.object_ids)

    def cleanup(self):
        """
        Cleanup resources when the workflow is destroyed.
        """
        pass


if __name__ == "__main__":
    ros_node = RosBridge.init_node("WorkflowRosService")
    robot_config = rospy.get_param("~robot_config")
    robot_id = rospy.get_param("~robot_id")
    client_config, _ = ConfigLoader.load()
    robot_config = ConfigLoader.load_robot_config(
        robot_config_path=robot_config, robot_id=robot_id
    )
    stop_handler = RosBridge.create_stop_handler()
    work_flow = WorkFlow(ros_node, stop_handler, client_config)
    work_flow.query(text_prompt="", enable_pointcloud=True)
    while not RosBridge.should_exit(work_flow.stop_handler):
        RosBridge.spin_once(node=ros_node, timeout_sec=0.01)
        time.sleep(0.1)
