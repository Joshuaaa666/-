cmake_minimum_required(VERSION 3.0.2)
project(embodied_perception_msgs_ros1)

find_package(catkin REQUIRED COMPONENTS
  message_generation
  std_msgs
  sensor_msgs
)

add_message_files(
  DIRECTORY msg
  FILES
  KinectImages.msg
  PlanningActions.msg
  PlanningAction.msg
  PlanningActionFeedBack.msg
  HumanInteract.msg
  RobotActionRequest.msg
)

add_service_files(
  DIRECTORY srv
  FILES
  QueryPerception.srv
  QueryObjectPose.srv
  CreatePerceptionSession.srv
  EnableGraphBuilding.srv
)

generate_messages(
  DEPENDENCIES
  std_msgs
  sensor_msgs
)

catkin_package(
  CATKIN_DEPENDS message_runtime std_msgs sensor_msgs
)

include_directories(
  ${catkin_INCLUDE_DIRS}
)
