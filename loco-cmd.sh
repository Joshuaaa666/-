#!/bin/sh
if [ ! "$1" ]; then
  echo "Usage: $0 cmd_id cmd_param"
  echo "  damp: 900 0"
  echo "  standup: 901 0"
  echo "  walk: 902 0"
  echo "  walk: 902 1 # softwalk"
  exit 1
fi

rostopic pub /robot/highlevel_cmd embodied_perception_msgs_ros1/RobotActionRequest "{cmd_id: $1, cmd_param: $2}" --once
