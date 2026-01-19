import time
from embodied_perception.common.utils.colored_logger import ColoredLogger

# TODO(victorscsu): Make it configurable
PRINT_TIME_PROFILE = True


class Tictoc:
    def __init__(self):
        self.print_time = PRINT_TIME_PROFILE
        self.logger = ColoredLogger.get_logger(__name__)

    def tic(self):
        self.start = time.time()

    def toc(self, msg=""):
        time_millisecs = (time.time() - self.start) * 1000
        if self.print_time:
            str_msg = msg + ", time cost: %.2f millisecs" % (time_millisecs)
            self.logger.info(str_msg)
        return time_millisecs
