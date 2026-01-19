#!/usr/bin/env python3

# Copyright 2025 Tencent. All rights reserved.
import os
import sys
import rospy

from embodied_perception.sdk.tools.navigation_point_collector.navigation_point_collector import (
    NavigationPointCollector)
from embodied_perception.sdk.tools.navigation_point_collector.pseudo_hierarchical_graph_convertor import (
    PseudoHierarchicalGraphConvertor
)
from embodied_perception.sdk.ros.ros_bridge import RosBridge


def main():
    """Main function for navigation point collection and conversion pipeline"""
    # Initialize ROS node
    ros_node = RosBridge.init_node("NavigationPointCollectorNode")

    # Get parameters from ROS parameter server
    target_frame = rospy.get_param('~target_frame', '/xman/world_link')
    source_frame = rospy.get_param('~source_frame', 'base_link')
    nav_point_output = rospy.get_param('~nav_point_output',
                                       'tools/navigation_point_collector/data/navigation_points.json')
    graph_output = rospy.get_param('~graph_output',
                                   'tools/navigation_point_collector/data/navigation_points_graph.json')

    # Only get the file parameters if they exist (set conditionally in launch file)
    corpus_file = rospy.get_param('~corpus_file', '')
    pre_build_file = rospy.get_param('~pre_build_file', '')

    # Determine mode - default to full pipeline
    collect_mode = True
    convert_mode = True

    # Ensure data directory exists
    if os.path.dirname(nav_point_output):
        os.makedirs(os.path.dirname(nav_point_output), exist_ok=True)
    if os.path.dirname(graph_output):
        os.makedirs(os.path.dirname(graph_output), exist_ok=True)

    # Step 1: Collect navigation points
    if collect_mode:
        print("=== Starting Navigation Point Collection ===")
        try:
            collector = NavigationPointCollector(
                target_frame=target_frame,
                source_frame=source_frame,
                pre_build_file=pre_build_file,
                corpus_file=corpus_file,
                output_file=nav_point_output
            )
            collector.run()
            print(f"Navigation points collected and saved to: {nav_point_output}")
        except KeyboardInterrupt:
            print("Navigation point collection interrupted by user")
            sys.exit(0)
        except Exception as e:  # pylint: disable=broad-except
            print(f"Error during navigation point collection: {e}")
            sys.exit(1)

    # Step 2: Convert to room nodes
    if convert_mode:
        print("=== Starting Navigation Points Conversion ===")
        try:
            # Check if input file exists
            input_file = nav_point_output  # Use the output from collection step
            if not os.path.exists(input_file):
                print(f"Navigation points file not found: {input_file}")
                sys.exit(1)

            convertor = PseudoHierarchicalGraphConvertor(input_file=input_file)
            room_nodes = convertor.convert_all_scenes()
            convertor.save_room_nodes(room_nodes, output_file=graph_output)

            print(f"Successfully converted {len(room_nodes)} scenes to room nodes")
            print(f"Room nodes saved to: {graph_output}")

        except Exception as e:  # pylint: disable=broad-except
            print(f"Error during conversion: {e}")
            sys.exit(1)

    RosBridge.shutdown(ros_node)
    print("=== Pipeline completed successfully ===")


if __name__ == "__main__":
    main()
