# Copyright 2025 Tencent. All rights reserved.
import logging
import time
import os
from colorlog import ColoredFormatter


DEFAULT_LOG_DIR = '/data/roboticsx/log'


class ColoredLogger:
    """
    A wrapper class for color logging configuration

    Attributes:
        _initialized (bool): Flag indicating if logging is initialized
    """

    _initialized = False

    def __init__(self, log_path=None):
        """
        Initialize the color logger configuration
        """
        if not ColoredLogger._initialized:
            self._setup_logging(log_path)
            ColoredLogger._initialized = True

    def _setup_logging(self, log_path):
        """
        Internal method to configure color logging with customizable format.
        The default format includes:
        - Timestamp (asctime)
        - Log level (levelname)
        - Source filename and line number (filename:lineno)
        - Log message

        Format specifiers available:
        %(asctime)s    - Human-readable time (format controlled by datefmt)
        %(levelname)s  - Log level name (DEBUG/INFO/WARNING/ERROR/CRITICAL)
        %(filename)s   - Source filename where logging call was made
        %(lineno)d     - Source line number where logging call was made
        %(message)s    - The logged message
        %(log_color)s  - ANSI color code (for colorlog integration)

        Args:
            log_path (str): Logging file path
        """
        formatter = ColoredFormatter(
            '%(asctime)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(log_color)s%(message)s',
            datefmt='%Y-%m-%d %H:%M:%S',
            log_colors={
                'DEBUG': 'cyan',
                'INFO': 'white',
                'WARNING': 'yellow',
                'ERROR': 'red',
                'CRITICAL': 'red,bg_white',
            }
        )

        handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        handler.setLevel(logging.INFO)

        root_logger = logging.getLogger()
        root_logger.handlers.clear()
        root_logger.addHandler(handler)
        if log_path is None:
            if not os.path.exists(DEFAULT_LOG_DIR):
                print(f"Please create directory `{DEFAULT_LOG_DIR}` to enable log caching to file")
                return
            try:
                from embodied_perception.sdk.ros.ros_bridge import RosBridge
                suffix = RosBridge.get_param('LAUNCH_TIME_PARAM').strip()
                print(f"Using `LAUNCH_TIME_PARAM` ros param to specify log path")
            except Exception:  # pylint: disable=broad-except
                localtime = time.localtime()
                suffix = time.strftime("%Y-%m-%d_%H-%M-%S", localtime).strip()

            log_path = f'{DEFAULT_LOG_DIR}/embodied_perception-{suffix}.log'
        print(f"Logging to file: {log_path}")
        file_handler = logging.FileHandler(log_path)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    @staticmethod
    def get_logger(name=None):
        """
        Static method to get a configured logger instance with CHECK methods

        Args:
            name (str): Logger name (default: None for root logger)

        Returns:
            logging.Logger: Configured logger instance with enhanced CHECK methods
        """
        # Ensure initialization
        if not ColoredLogger._initialized:
            ColoredLogger()

        logger = logging.getLogger(name)

        # Add basic CHECK methods
        def check(condition, message=None):
            if not condition:
                if message is None:
                    message = "Check failed"
                logger.error(message)
                raise AssertionError(message)

        # Attach all CHECK methods to logger
        logger.check = check

        return logger
