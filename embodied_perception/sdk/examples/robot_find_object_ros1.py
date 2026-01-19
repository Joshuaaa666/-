# Copyright 2025 Tencent. All rights reserved.
import rospy
from geometry_msgs.msg import PoseStamped
from embodied_perception_msgs_ros1.srv import QueryObjectPose, QueryObjectPoseRequest

if __name__ == "__main__":
    rospy.init_node("RobotFindObject", disable_signals=False)
    rospy.wait_for_service('perception/query_object_pose')
    query_object_pose = rospy.ServiceProxy('perception/query_object_pose', QueryObjectPose)
    goal_pub = rospy.Publisher('/move_base_simple/goal', PoseStamped, queue_size=10)
    while not rospy.is_shutdown():
        # Checks for user input in non-blocking way
        try:
            text = input("\nEnter prompt (type `Exit` to quit): ")
            if not text.strip():  # Only process non-empty input
                continue
            elif text == "Exit":
                break
        except EOFError:
            continue  # Ignores EOF errors during non-blocking input
        req = QueryObjectPoseRequest()
        req = text.strip()
        response = query_object_pose(req)
        if response.status != 0:
            print(f"Status: {response.status}, Response: {response.response_text}")
        else:
            print(f"Response: {response.response_text}")
            goal_pub.publish(response.pose)
