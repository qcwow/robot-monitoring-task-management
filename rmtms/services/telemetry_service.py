"""TelemetryService driving 1Hz robot movement, battery, and rule checks."""
from __future__ import annotations

import math
import random
import threading
from typing import Dict, Optional

from ..models import OperationLog, Robot, RobotStatus, Task, TaskStatus, TelemetryRecord
from ..storage import Database
from .alert_service import AlertService
from .scheduler import TaskScheduler


class TelemetryService:
    def __init__(
        self,
        db: Database,
        robots: Dict[str, Robot],
        tasks: Dict[str, Task],
        scheduler: TaskScheduler,
        alert_service: AlertService,
        tick_interval: float = 1.0,
    ) -> None:
        self.db = db
        self.robots = robots
        self.tasks = tasks
        self.scheduler = scheduler
        self.alert_service = alert_service
        self.tick_interval = tick_interval
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="rmtms-telemetry")
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            self.step()
            self._stop_evt.wait(self.tick_interval)

    def step(self) -> None:
        with self._lock:
            for robot in list(self.robots.values()):
                if robot.status == RobotStatus.OFFLINE:
                    continue
                self._advance_robot(robot)
            self.scheduler.try_dispatch_pending()

    def _move_towards(self, robot: Robot, tx: float, ty: float, step_dist: float) -> bool:
        dx = tx - robot.pos_x
        dy = ty - robot.pos_y
        dist = math.hypot(dx, dy)
        if dist <= step_dist:
            robot.pos_x = tx
            robot.pos_y = ty
            return True
        ratio = step_dist / dist
        robot.pos_x += dx * ratio
        robot.pos_y += dy * ratio
        return False

    def _advance_robot(self, robot: Robot) -> None:
        new_x, new_y = robot.pos_x, robot.pos_y
        new_batt = robot.battery_level
        new_temp = robot.temperature
        new_cpu = robot.cpu_usage
        new_speed = 0.0

        if robot.status == RobotStatus.WORKING and robot.current_task_id:
            task = self.tasks.get(robot.current_task_id)
            if task and task.status == TaskStatus.RUNNING:
                wp = task.next_waypoint()
                if wp:
                    arrived = self._move_towards(robot, wp.target_x, wp.target_y, 5.2)
                    new_x, new_y = robot.pos_x, robot.pos_y
                    new_speed = 1.4
                    new_batt = max(0.0, robot.battery_level - 0.55)
                    new_temp = min(72.0, robot.temperature + random.uniform(-0.15, 0.35))
                    new_cpu = min(88.0, max(35.0, robot.cpu_usage + random.uniform(-3.0, 3.0)))
                    if arrived:
                        wp.mark_reached()
                        self.db.save_task(task)
                        if task.next_waypoint() is None:
                            task.complete()
                            robot.finish_task()
                            self.db.save_task(task)
                            OperationLog.create(
                                "ROBOT",
                                "TASK_COMPLETED",
                                task.task_id,
                                f"{robot.robot_id} 已完成全部航点，任务《{task.title}》完成",
                            ).record(self.db)
                else:
                    task.complete()
                    robot.finish_task()
                    self.db.save_task(task)
        elif robot.status == RobotStatus.CHARGING:
            arrived = self._move_towards(robot, robot.charge_station_x, robot.charge_station_y, 6.0)
            new_x, new_y = robot.pos_x, robot.pos_y
            new_speed = 0.0 if arrived else 0.9
            new_batt = min(100.0, robot.battery_level + (3.2 if arrived else 0.2))
            new_temp = max(32.0, robot.temperature - 0.3)
            new_cpu = max(14.0, robot.cpu_usage - 1.5)
        elif robot.status == RobotStatus.IDLE:
            new_batt = max(0.0, robot.battery_level - 0.05)
            new_temp = max(33.0, robot.temperature + random.uniform(-0.25, 0.2))
            new_cpu = min(35.0, max(12.0, robot.cpu_usage + random.uniform(-1.5, 1.5)))
        elif robot.status in (RobotStatus.FAULT, RobotStatus.EMERGENCY_STOP):
            new_speed = 0.0
            new_cpu = max(10.0, robot.cpu_usage - 1.0)

        rec = TelemetryRecord.create(
            robot_id=robot.robot_id,
            battery=new_batt,
            temperature=new_temp,
            cpu_usage=new_cpu,
            pos_x=new_x,
            pos_y=new_y,
            speed=new_speed,
        )
        robot.update_telemetry(rec)
        if robot.status == RobotStatus.CHARGING and robot.battery_level >= 95.0:
            robot.complete_charging()
            OperationLog.create("ROBOT", "CHARGE_COMPLETE", robot.robot_id, "电量已充满(>=95%)，恢复空闲待命").record(self.db)
        self.db.save_robot(robot)
        self.db.save_telemetry(rec)
        self.alert_service.evaluate_rules(robot, rec)

    def push_telemetry(self, robot_id: str, battery: float, temperature: float, sensor_fault: bool = False) -> list:
        robot = self.robots.get(robot_id)
        if robot is None:
            return []
        rec = TelemetryRecord.create(
            robot_id=robot_id,
            battery=battery,
            temperature=temperature,
            cpu_usage=robot.cpu_usage,
            pos_x=robot.pos_x,
            pos_y=robot.pos_y,
            speed=robot.speed,
            sensor_fault=sensor_fault,
        )
        robot.update_telemetry(rec)
        self.db.save_robot(robot)
        self.db.save_telemetry(rec)
        return self.alert_service.evaluate_rules(robot, rec)
