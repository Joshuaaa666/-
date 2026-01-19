#!/bin/sh

rostopic pub /move_base/cancel actionlib_msgs/GoalID "{}" -1
rostopic pub /robot/vel_cmd geometry_msgs/Twist "{linear: {x: 0, y: 0, z: 0}, angular: {x: 0.0, y: 0.0, z: 0}}" --once
