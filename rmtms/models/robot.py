"""Robot and TelemetryRecord domain models."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, Optional

from .enums import RobotStatus

if TYPE_CHECKING:
    from .alert import ControlCommand
    from .task import Task


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class TelemetryRecord:
    record_id: str
    robot_id: str
    timestamp: str
    battery: float
    temperature: float
    cpu_usage: float
    pos_x: float
    pos_y: float
    speed: float
    sensor_fault: bool = False

    @classmethod
    def create(
        cls,
        robot_id: str,
        battery: float,
        temperature: float,
        cpu_usage: float,
        pos_x: float,
        pos_y: float,
        speed: float,
        sensor_fault: bool = False,
    ) -> "TelemetryRecord":
        return cls(
            record_id=f"TEL-{uuid.uuid4().hex[:8].upper()}",
            robot_id=robot_id,
            timestamp=utc_now_iso(),
            battery=round(max(0.0, min(100.0, battery)), 2),
            temperature=round(temperature, 2),
            cpu_usage=round(max(0.0, min(100.0, cpu_usage)), 2),
            pos_x=round(pos_x, 2),
            pos_y=round(pos_y, 2),
            speed=round(max(0.0, speed), 2),
            sensor_fault=sensor_fault,
        )

    def is_abnormal(self, low_battery_threshold: float = 15.0, high_temp_threshold: float = 75.0) -> bool:
        return (
            self.battery < low_battery_threshold
            or self.temperature > high_temp_threshold
            or self.sensor_fault
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "recordId": self.record_id,
            "robotId": self.robot_id,
            "timestamp": self.timestamp,
            "battery": self.battery,
            "temperature": self.temperature,
            "cpuUsage": self.cpu_usage,
            "posX": self.pos_x,
            "posY": self.pos_y,
            "speed": self.speed,
            "sensorFault": self.sensor_fault,
        }


@dataclass
class Robot:
    robot_id: str
    name: str
    model: str
    battery_level: float = 100.0
    temperature: float = 36.0
    pos_x: float = 0.0
    pos_y: float = 0.0
    status: RobotStatus = RobotStatus.IDLE
    current_task_id: Optional[str] = None
    cpu_usage: float = 18.0
    speed: float = 0.0
    charge_station_x: float = 10.0
    charge_station_y: float = 10.0
    trail: list = field(default_factory=list)

    def update_telemetry(self, record: TelemetryRecord) -> None:
        self.battery_level = record.battery
        self.temperature = record.temperature
        self.cpu_usage = record.cpu_usage
        self.pos_x = record.pos_x
        self.pos_y = record.pos_y
        self.speed = record.speed
        self.trail.append({"x": self.pos_x, "y": self.pos_y})
        if len(self.trail) > 40:
            self.trail = self.trail[-40:]

    def assign_task(self, t: "Task") -> bool:
        if self.status != RobotStatus.IDLE or self.battery_level < 20.0:
            return False
        self.current_task_id = t.task_id
        self.status = RobotStatus.WORKING
        t.assigned_robot_id = self.robot_id
        return True

    def execute_command(self, c: "ControlCommand") -> bool:
        if c.cmd_type == "E_STOP":
            self.status = RobotStatus.EMERGENCY_STOP
            self.speed = 0.0
            c.ack_status = "ACK_EMERGENCY_STOP"
            return True
        if c.cmd_type == "RELEASE_STOP":
            if self.status == RobotStatus.EMERGENCY_STOP:
                self.status = RobotStatus.IDLE
                self.current_task_id = None
                c.ack_status = "ACK_RELEASED"
                return True
            c.ack_status = "IGNORED"
            return False
        if c.cmd_type == "RETURN_CHARGE":
            self.return_to_charge()
            c.ack_status = "ACK_CHARGING"
            return True
        if c.cmd_type == "RESET_FAULT":
            if self.status == RobotStatus.FAULT:
                self.status = RobotStatus.IDLE
                self.current_task_id = None
                self.temperature = min(self.temperature, 42.0)
                c.ack_status = "ACK_RESET"
                return True
            c.ack_status = "IGNORED"
            return False
        c.ack_status = "UNKNOWN_CMD"
        return False

    def return_to_charge(self) -> None:
        if self.status in (RobotStatus.IDLE, RobotStatus.WORKING, RobotStatus.FAULT):
            self.current_task_id = None
            self.status = RobotStatus.CHARGING
            self.speed = 0.8

    def finish_task(self) -> None:
        self.current_task_id = None
        self.speed = 0.0
        if self.status == RobotStatus.WORKING:
            self.status = RobotStatus.IDLE

    def mark_fault(self) -> None:
        self.speed = 0.0
        self.status = RobotStatus.FAULT

    def mark_offline(self) -> None:
        self.speed = 0.0
        self.status = RobotStatus.OFFLINE

    def complete_charging(self) -> None:
        if self.status == RobotStatus.CHARGING and self.battery_level >= 95.0:
            self.status = RobotStatus.IDLE
            self.speed = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "robotId": self.robot_id,
            "name": self.name,
            "model": self.model,
            "batteryLevel": round(self.battery_level, 1),
            "temperature": round(self.temperature, 1),
            "cpuUsage": round(self.cpu_usage, 1),
            "posX": round(self.pos_x, 1),
            "posY": round(self.pos_y, 1),
            "speed": round(self.speed, 2),
            "status": self.status.value,
            "currentTaskId": self.current_task_id,
            "chargeStation": {"x": self.charge_station_x, "y": self.charge_station_y},
            "trail": self.trail[-25:],
        }
