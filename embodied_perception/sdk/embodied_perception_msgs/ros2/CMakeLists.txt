cmake_minimum_required(VERSION 3.5)
project(embodied_perception_msgs_ros2)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(std_msgs REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "srv/QueryObjectPose.srv"
  "srv/QueryPerception.srv"
  "msg/HumanInteract.msg"
  "msg/KinectImages.msg"
  "srv/CreatePerceptionSession.srv"
  "srv/EnableGraphBuilding.srv"
  "msg/PlanningActionsRos2.msg"
  "msg/PlanningAction.msg"
  "msg/PlanningActionFeedBackRos2.msg"
  "msg/RobotActionRequest.msg"
  DEPENDENCIES sensor_msgs std_msgs
)

ament_export_dependencies(rosidl_default_runtime)

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  set(ament_cmake_copyright_FOUND TRUE)
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()
ament_package()
