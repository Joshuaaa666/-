# Copyright 2025 Tencent. All rights reserved.
import json
from typing import Dict, List, Any, Optional

from embodied_perception.common.utils.colored_logger import ColoredLogger


class JsonLoader:
    """
    A class for loading and processing JSON files with error handling and logging

    Attributes:
        logger: Configured logger instance
    """

    def __init__(self):
        """Initialize the JSON loader with logger"""
        self.logger = ColoredLogger.get_logger(__name__)

    def load(self, file_path: str) -> List[Dict[str, Any]]:
        """
        Load JSON data from file and convert to list of dictionaries

        Args:
            file_path: Path to the JSON file

        Returns:
            List of dictionaries containing the JSON data

        Raises:
            FileNotFoundError: If file doesn't exist
            json.JSONDecodeError: If file contains invalid JSON
        """
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            self.logger.info(f"Successfully loaded JSON from {file_path}")
            return data
        except FileNotFoundError as e:
            self.logger.error(f"JSON file not found at {file_path}")
            raise FileNotFoundError(f"JSON file not found at {file_path}") from e
        except json.JSONDecodeError as e:
            self.logger.error(f"Invalid JSON format in {file_path}")
            raise json.JSONDecodeError(f"Invalid JSON format in {file_path}", e.doc, e.pos) from e

    @staticmethod
    def print_data(data: List[Dict[str, Any]], max_items: Optional[int] = None) -> None:
        """
        Print JSON data in readable format

        Args:
            data: JSON data to print
            max_items: Maximum number of items to print (None for all)
        """
        if not data:
            print("No data to display")
            return

        for i, item in enumerate(data[:max_items], 1):
            print(f"\nItem {i}:")
            for key, value in item.items():
                print(f"  {key}: {value}")


if __name__ == "__main__":
    # Example usage
    loader = JsonLoader()
    try:
        import embodied_perception.cloud.hierarchical_graph.constants as constants
        scene_data = loader.load(constants.DATA_REPLAY_JSON_FILE)
        print("Successfully loaded JSON data:")
        JsonLoader.print_data(scene_data, max_items=3)  # Print first 3 items
    except Exception as e:  # pylint: disable=broad-except
        print(f"Error loading JSON: {str(e)}")
