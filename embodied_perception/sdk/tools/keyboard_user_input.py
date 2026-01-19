import time
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.ros.ros_messages import RosMessages
from embodied_perception.common.utils.colored_logger import ColoredLogger


if __name__ == "__main__":
    ros_node = RosBridge.init_node("MockUserInput")
    planning_human_interact_pub = RosBridge.create_publisher(
        ros_node,
        msg_type=RosMessages.HumanInteract,
        topic="perception/planning/human_interact",
        queue_size=10
    )
    stop_handler = RosBridge.create_stop_handler()
    logger = ColoredLogger.get_logger(__name__)
    while not RosBridge.should_exit(stop_handler):
        # Get input from keyboard
        text_prompt = input("Enter text prompt: ")

        print("text_prompt: ", text_prompt)
        if text_prompt.strip() == '':  # Check for empty input after stripping whitespace
            logger.warning("Empty input received")
            continue
        elif text_prompt.strip().lower() == 'exit':
            break
        # Prepare request
        msg = RosMessages.HumanInteract()
        msg.text_prompt = text_prompt

        # Response is not used
        planning_human_interact_pub.publish(msg)

        RosBridge.spin_once(node=ros_node, timeout_sec=0.01)
        time.sleep(0.1)
