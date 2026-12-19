"""Enums corresponding to UML <<enumeration>> RobotStatus and TaskStatus."""
from enum import Enum


class RobotStatus(str, Enum):
    IDLE = "IDLE"
    WORKING = "WORKING"
    CHARGING = "CHARGING"
    FAULT = "FAULT"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    OFFLINE = "OFFLINE"


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    ASSIGNED = "ASSIGNED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
