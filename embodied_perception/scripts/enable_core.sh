#!/bin/bash

ulimit -c unlimited
sudo mkdir -p /cores
sudo chmod 777 /cores
sudo sysctl -w kernel.core_pattern=/cores/core.%e.%p.%h.%t
