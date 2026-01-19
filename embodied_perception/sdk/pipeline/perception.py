#!/usr/bin/env python3

# Copyright 2025 Tencent. All rights reserved.
import threading
import time
import json
import traceback
from cv_bridge import CvBridge
import rospy
from embodied_perception.sdk.utils.config_loader import ConfigLoader
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.ros.ros_messages import RosServices
from embodied_perception.sdk.pipeline.http_client import HttpClient
from embodied_perception.sdk.pipeline.observation_collector import ObservationCollector
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.common.utils.query_content_type import QueryContentType
from embodied_perception.sdk.utils.retrieve_robot_id import retrieve_robot_id
from embodied_perception.sdk.tools.ota import ota


class Perception:
    def __init__(self, ros_node, stop_handler, client_config, robot_config, \
            override_prompt_classes, enable_graph_building) -> int:
        """
        Constructor for Perception class.

        Parameters
        ----------
        ros_node :
            The ROS node to create services on.
            Whether the perception server is remote, by default True.
        """
        self.ros_node = ros_node
        self.stop_handler = stop_handler
        self.http_client_lock = threading.Lock()
        self.http_client = None
        self.logger = ColoredLogger.get_logger(__name__)
        self.override_prompt_classes = override_prompt_classes
        self.client_config = client_config
        self.bridge = CvBridge()
        self.cloud_data_analysis_verbose = False
        self._create_session(robot_config)
        self._enable_graph_building(enable_graph_building)
        RosBridge.create_service(node=self.ros_node, service_name='perception/query', \
            service_type=RosServices.QueryPerception, handler=self._query_perception_service_callback)
        RosBridge.create_service(node=self.ros_node, service_name='perception/human_interact', \
            service_type=RosServices.HumanInteractSrv, handler=self._perception_human_interact_service_callback)

        self.obs_collector = ObservationCollector(self.client_config, \
            node=self.ros_node, stop_handler=self.stop_handler)
        self.thread = threading.Thread(target=self._send_env)
        self.thread.start()

    def _log(self, content, level='info'):
        if level == 'info':
            self.logger.info(content)
        elif level == 'warning':
            self.logger.warning(content)
        elif level == 'error':
            self.logger.error(content)

    def _create_session(self, robot_config):
        try:
            robot_id = robot_config['robot_id']
            if robot_id == "":
                rsp_data, code = retrieve_robot_id(self.client_config)
                if code != 0:
                    self.logger.error(f"retrieve_robot_id failed, Robot id shouldn't be empty, code: {code}")
                    return f"Request init exception: retrieve_robot_id failed", -1
                robot_id = rsp_data['device_id']
                import multiprocessing
                self.ota_daemon = multiprocessing.Process(target=ota, args=(rsp_data,))
                self.ota_daemon.daemon = True
                self.ota_daemon.start()
                robot_config['robot_id'] = robot_id

            response_text = ''
            with self.http_client_lock:
                if self.http_client is not None:
                    del self.http_client
                self.http_client = HttpClient()
                response_text, status_code = self.http_client.create(robot_config, \
                    self.client_config, self.override_prompt_classes)
            if not response_text or response_text == '':
                raise Exception('Empty response')

            if status_code != 200:
                raise Exception(f"status: {status_code}, "
                    f"response: {response_text}")
            response_dict = json.loads(response_text)

            # Check response
            if status_code == 200 and response_dict['code'] == 0:
                self._log(f"Created session with robot_id: {robot_config['robot_id']}")
            else:
                raise Exception(f"status: {status_code}, "
                    f"response: {response_text}, msg: {response_dict['msg']}")
        except Exception as e:  # pylint: disable=broad-except
            self._log(f"Create session failed: {str(e)}")
            return response_text, -1
        return response_text, 0

    def _send_env(self):
        """
        This method is used in the perception mode to periodically send the
        observed environment (color image, depth image, camera pose, frame idx,
        and timestamp) to the server. The response is ignored.

        The method runs in a separate thread and continues until the node is
        shutdown or the stop handler is triggered.

        Parameters
        ----------

        None

        Returns
        -------
        None
        """
        while (not RosBridge.should_exit() and not self.stop_handler.should_stop()):
            obs = self.obs_collector.get_obs()
            if obs is None:
                time.sleep(0.01)
                continue
            with self.http_client_lock:
                if self.http_client is None:
                    time.sleep(1)
                    continue
                _, _ = self.http_client.send_env(obs, start_attr_building=None, enable_graph_building=None)

    def _query_perception(self, enable_pointcloud, text_prompt, image_prompt=None):
        """
        Queries the perception model with the specified text prompt.
        """
        answer = ''
        object_ids = []
        graph_str = None
        pcd_str = None
        status_code = -1
        try:
            # Prepare request
            if text_prompt != '':
                self._log(f"Text prompt: {text_prompt}")
            # TODO(victorscsu): Support image prompt
            response_text, status_code = self.http_client.query(enable_pointcloud, text_prompt, image_prompt)

            # Process response
            if not response_text or response_text == '':
                raise Exception('Empty response')
            response_dict = json.loads(response_text)
            if status_code == 200 and response_dict['code'] == 0:
                object_ids = response_dict['queried_objects']['ids']
                answer = response_dict['answer']
                graph_str = response_dict['graph']['nodes']
                pcd_str = response_dict['graph']['pcl']
                if self.cloud_data_analysis_verbose:
                    self._analyze_data_from_cloud(response_dict)
                # TODO(victorscsu): Other code
                if "graph_query_result" in response_dict and \
                        QueryContentType.nearest_nav_point in response_dict['graph_query_result'] and \
                        response_dict['graph_query_result'][QueryContentType.nearest_nav_point]:
                    print(f"Nearest nav point: "
                          f"{response_dict['graph_query_result'][QueryContentType.nearest_nav_point]}")
                status_code = 0
            else:
                raise Exception(f"status: {status_code}, "
                                f"code: {response_dict['code']}, msg: {response_dict['msg']}",
                                f"traceback: {traceback.format_exc()}")
        except Exception as e:  # pylint: disable=broad-except
            self._log(f"Query service call failed: {str(e)} with traceback: {traceback.format_exc()}")
            status_code = -1
        return answer, object_ids, graph_str, pcd_str, status_code

    def _analyze_data_from_cloud(self, response_dict):
        if 'debug_info' in response_dict:
            self.logger.info("-" * 50)
            self.logger.info(f"serialize_time: {response_dict['debug_info']['serialize_time']}")
            self.logger.info(f"msgpack_time: {response_dict['debug_info']['msgpack_time']}")
            self.logger.info(f"npz_time: {response_dict['debug_info']['npz_time']}")
            self.logger.info(f"bytes_to_base64_time: {response_dict['debug_info']['bytes_to_base64_time']}")
            self.logger.info(f"total_time: {response_dict['debug_info']['total_time']}")

    def _query_perception_service_callback(self, req, response=None):
        """
        Handles the service callback for querying perception data.

        This function processes a request to query the perception service using
        the provided text and image prompts. It converts the image from the ROS
        message format and sends the query using the HTTP client. The response
        from the query is then returned.

        Parameters
        ----------
        req : object
            The request object containing `text_prompt`, `image_prompt`, and
            `enable_pointcloud` as input data.
        response : object, optional
            The response object to be populated and returned. Defaults to None.

        Returns
        -------
        response : object
            The response object populated with the query results, including the
            response text and status code.
        """

        image = None
        if len(req.image_prompt.data) != 0:
            image = self.bridge.compressed_imgmsg_to_cv2(req.image_prompt)
        if response is None:
            response = RosServices.QueryPerceptionResponse()
        with self.http_client_lock:
            from embodied_perception.common.utils.tic_toc import Tictoc
            http_query_profiler = Tictoc()
            http_query_profiler.tic()
            answer, object_ids, graph_str, pcd_str, status_code = \
                self._query_perception(req.enable_pointcloud, req.text_prompt, image)
            http_query_profiler.toc("Http Query")
        response.response_text = answer
        response.object_ids = object_ids
        response.graph = graph_str or ''
        response.pcd = pcd_str or ''
        response.status = status_code
        return response

    def _perception_human_interact_service_callback(self, req, response=None):
        """
        Handles the service callback for updating perception data.

        This function processes a request to interact with the perception service using
        the provided text and image prompts. It converts the image from the ROS
        message format and sends through the HTTP client. The response is then returned.

        Parameters
        ----------
        req : object
            The request object containing `text_prompt`, `image_prompt` as input data.
        response : object, optional
            The response object to be populated and returned. Defaults to None.

        Returns
        -------
        response : object
            The response object populated with the results, including the
            response text and status code.
        """
        image = None
        if len(req.image_prompt.data) != 0:
            image = self.bridge.compressed_imgmsg_to_cv2(req.image_prompt)
        if response is None:
            response = RosServices.HumanInteractSrvResponse()

        with self.http_client_lock:
            response_text, status_code = self.http_client.human_interact(req.text_prompt, image)
        response.response_text = response_text
        response.status = status_code
        return response

    def _enable_graph_building(self, start: bool):
        """
        Enables or disables building graph.
        """
        response_text, status_code = self.http_client.send_env(
            None, start_attr_building=None, enable_graph_building=start)
        if not response_text or response_text == '':
            self._log(f"Failed to enable building graph: response empty")
            return response_text, -1
        response_dict = json.loads(response_text)
        if status_code == 200 and response_dict['code'] == 0:
            self._log(f"Enable building graph: {start}")
        else:
            self._log(f"Failed to enable building graph: {start}")
            return response_text, -1
        return response_text, 0


if __name__ == "__main__":
    ros_node = RosBridge.init_node("PerceptionRosService")
    local_mode = rospy.get_param("~local_mode", False)
    robot_config = rospy.get_param("~robot_config")
    robot_id = rospy.get_param("~robot_id")
    enable_graph_building = rospy.get_param("~enable_graph_building")
    client_config, override_prompt_classes = ConfigLoader.load(local_mode)
    robot_config = ConfigLoader.load_robot_config(robot_config_path=robot_config, robot_id=robot_id)
    stop_handler = RosBridge.create_stop_handler()
    perception_service = Perception(ros_node, stop_handler, client_config, robot_config, \
        override_prompt_classes, enable_graph_building)
    while not RosBridge.should_exit(perception_service.stop_handler):
        RosBridge.spin_once(perception_service.ros_node, timeout_sec=0.1)
    RosBridge.shutdown(perception_service.ros_node, "perception shutdown")
