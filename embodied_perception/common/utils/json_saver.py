# Copyright 2025 Tencent. All rights reserved.
import json

from embodied_perception.common.utils.colored_logger import ColoredLogger


class JsonSaver:
    """
    A class for saving JSON data to JSON files with error handling and logging

    Attributes:
        logger: Configured logger instance
    """

    def __init__(self):
        """Initialize the JSON loader with logger"""
        self.logger = ColoredLogger.get_logger(__name__)

    def save(self, json_data, file_name: str = None, compact_mode=False):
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
        self.logger.check(file_name is not None, "file_name is None")
        with open(file_name, 'w') as f:
            if isinstance(json_data, list):
                # Start with opening bracket for lists
                f.write('[\n')
                # Write each object on a separate line with proper comma separation
                for i, item in enumerate(json_data):
                    line = json.dumps(item)
                    if i < len(json_data) - 1:
                        line += ','
                    f.write(line + '\n')
                # End with closing bracket
                f.write(']\n')
            elif isinstance(json_data, dict):
                # Directly write the dictionary as JSON
                if compact_mode:
                    f.write(json.dumps(json_data, ensure_ascii=False) + '\n')
                else:
                    f.write(json.dumps(json_data, indent=4) + '\n')
            else:
                raise ValueError("Unsupported JSON data type. Expected list or dict.")
        self.logger.info(f"JSON data saved to {file_name}")
