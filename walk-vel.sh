#!/bin/sh
if [ "$#" -ne 3 ]; then
  echo "Usage: $0 vx vy vyaw"
  exit 1
fi

rostopic pub /robot/vel_cmd geometry_msgs/Twist "{linear: {x: $1, y: $2, z: 0}, angular: {x: 0.0, y: 0.0, z: $3}}" --once
