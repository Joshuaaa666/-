# Copyright 2025 Tencent. All rights reserved.
from typing import List

from embodied_perception.common.utils.colored_logger import ColoredLogger
from embodied_perception.sdk.ros.graph_json_parser import GraphJsonParser


def retrieve_nearest_nav_point_to_robot(graph_json, robot_position: List[float], range_considered=1.0):
    logger = ColoredLogger.get_logger(__name__)

    if len(robot_position) < 2:
        logger.error("Robot position must contain at least [x, y] coordinates")
        return None

    object_level_name = "object"
    view_level_name = "view"
    room_level_name = "room"
    floor_level_name = "floor"
    graph_parser = GraphJsonParser(object_level_name, view_level_name, room_level_name, floor_level_name)
    graph_parser(graph_json)

    min_distance = float('inf')
    nearest_room_node = None

    # Only consider navigation points within a `range_considered` meter range
    for _, room_node in graph_parser.graph_dict[room_level_name].items():
        if 'navigation_points' not in room_node or not room_node['navigation_points']:
            continue

        for nav_point in room_node['navigation_points']:
            if 'position' not in nav_point:
                continue

            # Calculate squared 2D Euclidean distance (ignore z-axis)
            dx = nav_point['position'][0] - robot_position[0]
            dy = nav_point['position'][1] - robot_position[1]
            if abs(dx) > range_considered or abs(dy) > range_considered:
                continue
            distance_sq = dx**2 + dy**2

            if distance_sq > range_considered**2:
                continue

            if distance_sq < min_distance:
                min_distance = distance_sq
                nearest_room_node = room_node

    if nearest_room_node is None:
        logger.warning("No navigation points found in any room")
        return None

    return nearest_room_node


if __name__ == "__main__":
    import sys
    logger = ColoredLogger.get_logger(__name__)

    from embodied_perception.cloud.hierarchical_graph.hierarchical_graph import HierarchicalGraph
    import embodied_perception.cloud.hierarchical_graph.constants as constants
    from embodied_perception.common.utils.json_loader import JsonLoader

    JSON_FILE = constants.DATA_REPLAY_JSON_FILE
    if len(sys.argv) == 2:
        JSON_FILE = sys.argv[1]

    # Deserialize the the JSON file to a hierarchical graph
    try:
        json_data = JsonLoader().load(JSON_FILE)
    except Exception as e:
        logger.error(f"Error loading JSON data: {str(e)}")
        raise
    hierarchical_graph = HierarchicalGraph.deserialize(json_data)
    hierarchical_graph.print()

    # Serialize the hierarchical graph object to a JSON (str) representation
    graph_json = hierarchical_graph.serialize.serialize_graph(save_to_file=False)
    if constants.PRINT_DETAIL_GRAPH:
        print(graph_json)

    # Test: Get the nearest navigation point in room nodes
    logger.info("-" * 50)
    robot_position = [0.2, 0.2, 4]
    room_node = retrieve_nearest_nav_point_to_robot(graph_json, robot_position=robot_position)
    logger.check(room_node)
    logger.check(room_node['id'] == "room_1")
    logger.info(room_node)
    robot_position = [0.2, 0.1, 4]
    room_node = retrieve_nearest_nav_point_to_robot(graph_json, robot_position=robot_position)
    logger.check(room_node)
    logger.check(room_node['id'] == "room_0")
    logger.info(room_node)
    robot_position = [3, 0, 4]
    room_node = retrieve_nearest_nav_point_to_robot(graph_json, robot_position=robot_position)
    logger.check(not room_node)
