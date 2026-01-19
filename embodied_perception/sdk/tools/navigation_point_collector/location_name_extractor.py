# Copyright 2025 Tencent. All rights reserved.
import os
from typing import List, Dict

from embodied_perception.common.utils.json_loader import JsonLoader
from embodied_perception.common.utils.colored_logger import ColoredLogger


class LocationNameExtractor:
    """
    Uses JsonLoader to read ***.json file and extract name list from JSON file

    Attributes:
        json_loader: JsonLoader instance for loading JSON files
        file_path: JSON file path
    """

    def __init__(self, json_file_path: str):
        """
        Initialize LocationNameExtractor

        Args:
            json_file_path: JSON file path, must be provided and non-empty

        Raises:
            ValueError: If json_file_path is None or empty
        """
        self.json_loader = JsonLoader()

        if json_file_path is None or not str(json_file_path).strip():
            raise ValueError("JSON file path must be provided and cannot be empty")

        self.file_path = str(json_file_path).strip()
        self.logger = ColoredLogger.get_logger(__name__)

    def get_location_names(self) -> List[str]:
        """
        Read JSON file and return list of all names from JSON file

        Returns:
            List[str]: List containing all location names
        """
        try:
            # Validate file exists
            if not os.path.exists(self.file_path):
                raise FileNotFoundError(f"JSON file not found: {self.file_path}")

            data = self.json_loader.load(self.file_path)

            # Extract all names from the JSON array using identifier field
            if isinstance(data, list):
                names = [item.get('identifier') for item in data if item.get('identifier')]
            else:
                raise ValueError("Expected JSON array format, but got object")

            return names

        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"Error extracting location names: {e}")
            raise

    def get_location_names_as_dict(self) -> Dict[int, str]:
        """
        Convert location names list to dictionary with natural numbers as keys

        Returns:
            Dictionary with keys starting from 1 and values as location names
        """
        names = self.get_location_names()
        return {i + 1: name for i, name in enumerate(names)}

    def validate_file(self) -> bool:
        """
        Validate if JSON file exists and has correct format

        Returns:
            bool: Whether file is valid
        """
        try:
            self.json_loader.load(self.file_path)
            return True
        except Exception as e:  # pylint: disable=broad-except
            self.logger.error(f"File validation failed: {e}")
            return False


# Usage example
if __name__ == "__main__":
    try:
        # Must provide file path
        file_path = os.path.join(
            os.path.dirname(__file__),
            "data",
            "exhibition_data.json"
        )
        extractor = LocationNameExtractor(file_path)

        # Validate file
        if extractor.validate_file():
            print("File validation successful")

            # Get name list
            names = extractor.get_location_names()
            print(f"\nExtracted location names ({len(names)} total):")
            for name in names:
                print(f"  - {name}")

            # Get names as dictionary with natural number keys
            names_dict = extractor.get_location_names_as_dict()
            print(f"\nLocation names as dictionary:")
            for key, value in names_dict.items():
                print(f"  {key}: {value}")
        else:
            print("File validation failed, please check file path and format")
    except ValueError as e:
        print(f"Error: {e}")
