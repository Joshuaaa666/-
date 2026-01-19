import signal


class StopHandler:
    def __init__(self):
        self.should_stop_flag = False
        def signal_handler(sig, frame):
            self.should_stop_flag = True
            print('Received stop signal...')
        signal.signal(signal.SIGINT, signal_handler)

    def should_stop(self):
        return self.should_stop_flag
