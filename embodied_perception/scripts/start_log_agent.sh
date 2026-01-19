#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source $SCRIPT_DIR/bashrc

LOG_AGENT_SCRIPT="$SCRIPT_DIR/../sdk/agent/log_agent/scripts/log_agent.sh"
CLIENT_CONFIG_PATH=$SCRIPT_DIR/../sdk/client_configs/client_config.yaml
if [ ! -d /data/roboticsx/log_agent ]; then
    mkdir -p /data/roboticsx/log_agent
fi
AGENT_START_UP_LOG_PATH=/data/roboticsx/log_agent/start_up.log

rsp=$(python3  $SCRIPT_DIR/../sdk/utils/retrieve_robot_id.py -c $CLIENT_CONFIG_PATH)
ret_code=$?
if [ $ret_code -ne 0 ]; then
    echo -e "Failed to start log agent: retrieve_robot_id.py returned error\n" >> $AGENT_START_UP_LOG_PATH 2>&1
    exit 1
fi

robot_id=$(echo "$rsp" | grep -o "'device_id': '[^']*'" | sed "s/'device_id': '//;s/'$//")
access_token=$(grep '^cloud_algo_token:' $CLIENT_CONFIG_PATH | cut -d '"' -f 2)

echo "Starting log agent..." >> $AGENT_START_UP_LOG_PATH 2>&1
$LOG_AGENT_SCRIPT start $robot_id $access_token >> $AGENT_START_UP_LOG_PATH 2>&1

ret_code=$?
if [ $ret_code -ne 0 ]; then
    echo -e "Failed to start log agent, log saved in $AGENT_START_UP_LOG_PATH\n" >> $AGENT_START_UP_LOG_PATH 2>&1
    exit 1
else
    echo "Started log agent, log saved in $AGENT_START_UP_LOG_PATH" >> $AGENT_START_UP_LOG_PATH 2>&1
fi

