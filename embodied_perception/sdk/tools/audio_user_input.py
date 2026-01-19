import time
import os
from embodied_perception.sdk.ros.ros_bridge import RosBridge
from embodied_perception.sdk.ros.ros_messages import RosMessages
from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.audio.audio_manager import AudioManager


def on_asr_result(text_prompt):
    """Callback function when ASR result is received"""
    logger = ColoredLogger.get_logger(__name__)

    print(f"ASR Result: {text_prompt}")

    if text_prompt.strip() == '':
        logger.warning("Empty speech detected")
        return
    elif text_prompt.strip().lower() == 'exit':
        logger.info("Exit command received")
        return

    # Prepare request
    msg = RosMessages.HumanInteract()
    msg.text_prompt = text_prompt

    planning_human_interact_pub.publish(msg)


def on_interrupt():
    """Callback function when interrupt occurs"""
    logger = ColoredLogger.get_logger(__name__)
    logger.info("Interrupt received")


if __name__ == "__main__":
    ros_node = RosBridge.init_node("AudioUserInput")
    planning_human_interact_pub = RosBridge.create_publisher(
        ros_node,
        msg_type=RosMessages.HumanInteract,
        topic="perception/planning/human_interact",
        queue_size=10
    )
    stop_handler = RosBridge.create_stop_handler()
    logger = ColoredLogger.get_logger(__name__)

    # Check if G1 audio should be used (environment variable or ROS parameter)
    try:
        # Try ROS parameter first
        import rospy
        use_g1_audio = rospy.get_param("~use_g1_audio", False)
    except Exception as e:  # pylint: disable=broad-except
        # Fall back to environment variable
        use_g1_audio = os.getenv('USE_G1_AUDIO', 'false').lower() == 'true'

    logger.info(f"🔊 使用{'G1机器人' if use_g1_audio else 'PC'}扬声器")

    # Initialize AudioManager with callbacks
    audio_manager = AudioManager(
        on_asr_result=on_asr_result,
        on_interrupt=on_interrupt,
        use_g1_audio=use_g1_audio
    )

    logger.info("Audio input system initialized. Press and hold Shift+R to speak, release to stop.")
    logger.info("Say 'exit' to quit the program.")

    try:
        while not RosBridge.should_exit(stop_handler):
            # Check for exit command
            if audio_manager.asr_result and audio_manager.asr_result.strip().lower() == 'exit':
                logger.info("Exit command received, shutting down...")
                break

            RosBridge.spin_once(node=ros_node, timeout_sec=0.01)
            time.sleep(0.1)

    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received, shutting down...")
    finally:
        audio_manager.cleanup()
        logger.info("Audio input system cleaned up.")
