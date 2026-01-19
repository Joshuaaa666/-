# Copyright 2025 Tencent. All rights reserved.
import os


def get_robotics_config_root():
    """Get environment variable value and validate directory existence"""
    robotics_config_root = os.environ.get('ROBOTICS_CONFIG_ROOT')

    # Check if environment variable is set
    if not robotics_config_root:
        raise ValueError("ROBOTICS_CONFIG_ROOT environment variable is not set")

    # Check if the directory exists
    if not os.path.exists(robotics_config_root):
        raise ValueError(f"ROBOTICS_CONFIG_ROOT directory does not exist: {robotics_config_root}")

    # Check if it's actually a directory
    if not os.path.isdir(robotics_config_root):
        raise ValueError(f"ROBOTICS_CONFIG_ROOT is not a directory: {robotics_config_root}")

    print(f"ROBOTICS_CONFIG_ROOT = {robotics_config_root}")

    # Also check if the specific navigation directory structure exists
    nav_dir = os.path.join(robotics_config_root, "embodied_perception/sdk/navigation")
    if not os.path.exists(nav_dir):
        print(f"Navigation directory does not exist: {nav_dir}")
        print("This may cause issues when trying to access launch files or save maps")

    return robotics_config_root
