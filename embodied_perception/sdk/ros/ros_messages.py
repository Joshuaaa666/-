from embodied_perception.sdk.ros.ros_bridge import RosBridge

if RosBridge.is_ros2():
    from visualization_msgs.msg import Marker
    from geometry_msgs.msg import PoseStamped
    from embodied_perception_msgs_ros2.srv import CreatePerceptionSession
    from embodied_perception_msgs_ros2.msg import PlanningActionsRos2
    from embodied_perception_msgs_ros2.msg import PlanningAction
    from embodied_perception_msgs_ros2.msg import PlanningActionFeedBackRos2
    from embodied_perception_msgs_ros2.srv import QueryPerception
    from embodied_perception_msgs_ros2.srv import EnableGraphBuilding
    from embodied_perception_msgs_ros2.msg import KinectImages
    from embodied_perception_msgs_ros2.msg import HumanInteract as HumanInteractMsg
    from embodied_perception_msgs_ros2.msg import RobotActionRequest
    from embodied_perception_msgs_ros2.srv import HumanInteractSrv
    from move_base_msgs.msg import MoveBaseActionResult
else:
    from visualization_msgs.msg import Marker
    from geometry_msgs.msg import PoseStamped
    from embodied_perception_msgs_ros1.srv import CreatePerceptionSession,\
    CreatePerceptionSessionResponse, CreatePerceptionSessionRequest
    from embodied_perception_msgs_ros1.srv import QueryPerception, QueryPerceptionResponse, QueryPerceptionRequest
    from embodied_perception_msgs_ros1.srv import EnableGraphBuilding,\
    EnableGraphBuildingResponse, EnableGraphBuildingRequest
    from embodied_perception_msgs_ros1.msg import PlanningActions  # pylint: disable=unused-import
    from embodied_perception_msgs_ros1.msg import PlanningAction   # pylint: disable=unused-import
    from embodied_perception_msgs_ros1.msg import PlanningActionFeedBack  # pylint: disable=unused-import
    from embodied_perception_msgs_ros1.srv import QueryObjectPose,\
    QueryObjectPoseResponse, QueryObjectPoseRequest, HumanInteractSrv
    from embodied_perception_msgs_ros1.msg import KinectImages
    from embodied_perception_msgs_ros1.msg import HumanInteract as HumanInteractMsg
    from embodied_perception_msgs_ros1.msg import RobotActionRequest
    from move_base_msgs.msg import MoveBaseActionResult


class RosServices:

    CreatePerceptionSession = CreatePerceptionSession
    QueryPerception = QueryPerception
    EnableGraphBuilding = EnableGraphBuilding
    QueryObjectPose = QueryObjectPose
    HumanInteractSrv = HumanInteractSrv

    @staticmethod
    def EnableGraphBuildingRequest():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return EnableGraphBuilding.Request()
        else:
            return EnableGraphBuildingRequest()

    @staticmethod
    def EnableGraphBuildingResponse():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return EnableGraphBuilding.Response()
        else:
            return EnableGraphBuildingResponse()

    @staticmethod
    def CreatePerceptionSessionRequest():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return CreatePerceptionSession.Request()
        else:
            return CreatePerceptionSessionRequest()

    @staticmethod
    def CreatePerceptionSessionResponse():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return CreatePerceptionSession.Response()
        else:
            return CreatePerceptionSessionResponse()

    @staticmethod
    def QueryPerceptionRequest():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return QueryPerception.Request()
        else:
            return QueryPerceptionRequest()

    @staticmethod
    def QueryPerceptionResponse():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return QueryPerception.Response()
        else:
            return QueryPerceptionResponse()

    @staticmethod
    def QueryObjectPoseRequest():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return QueryObjectPose.Request()
        else:
            return QueryObjectPoseRequest()

    @staticmethod
    def QueryObjectPoseResponse():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return QueryObjectPose.Response()
        else:
            return QueryObjectPoseResponse()

    @staticmethod
    def HumanInteractSrvRequest():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return HumanInteractSrv.Request()
        else:
            return HumanInteractSrvRequest()

    @staticmethod
    def HumanInteractSrvResponse():  # pylint: disable=invalid-name
        if RosBridge.is_ros2():
            return HumanInteractSrv.Response()
        else:
            return HumanInteractSrvResponse()


class RosMessages:

    KinectImages = KinectImages
    PoseStamped = PoseStamped
    Marker = Marker
    MoveBaseActionResult = MoveBaseActionResult
    RobotActionRequest = RobotActionRequest
    HumanInteract = HumanInteractMsg
    if RosBridge.is_ros2():
        PlanningActions = PlanningActionsRos2
        PlanningActionFeedBack = PlanningActionFeedBackRos2
    else:
        PlanningActions = PlanningActions
        PlanningActionFeedBack = PlanningActionFeedBack
    PlanningAction = PlanningAction
