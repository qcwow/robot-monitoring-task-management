"""AlertService and NotificationGateway (UC002)."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from ..models import AlertRecord, OperationLog, Robot, RobotStatus, Task, TelemetryRecord
from ..storage import Database


class NotificationGateway:
    def __init__(self) -> None:
        self.sent_history: List[Dict[str, Any]] = []

    def send_alert_notification(self, alert: AlertRecord) -> str:
        payload = {
            "alertId": alert.alert_id,
            "robotId": alert.robot_id,
            "severity": alert.severity,
            "message": alert.message,
            "channel": "SMS/EMAIL/DINGTALK",
            "status": "DELIVERED",
        }
        self.sent_history.append(payload)
        if len(self.sent_history) > 100:
            self.sent_history = self.sent_history[-100:]
        return "NOTIFY_ACK"


class AlertService:
    def __init__(
        self,
        db: Database,
        robots: Dict[str, Robot],
        tasks: Dict[str, Task],
        gateway: Optional[NotificationGateway] = None,
    ) -> None:
        self.db = db
        self.robots = robots
        self.tasks = tasks
        self.gateway = gateway or NotificationGateway()
        self.low_battery_threshold: float = 15.0
        self.high_temp_threshold: float = 75.0
        self.dedup_window_sec: int = 60
        self._recent_alert_ts: Dict[str, float] = {}
        self.alerts: Dict[str, AlertRecord] = {a.alert_id: a for a in db.load_alerts(limit=150)}

    def update_rules(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        if "lowBatteryThreshold" in cfg:
            self.low_battery_threshold = max(5.0, min(40.0, float(cfg["lowBatteryThreshold"])))
        if "highTempThreshold" in cfg:
            self.high_temp_threshold = max(50.0, min(100.0, float(cfg["highTempThreshold"])))
        return {
            "lowBatteryThreshold": self.low_battery_threshold,
            "highTempThreshold": self.high_temp_threshold,
            "dedupWindowSec": self.dedup_window_sec,
        }

    def _can_emit(self, robot_id: str, alert_type: str) -> bool:
        key = f"{robot_id}:{alert_type}"
        now = time.monotonic()
        last = self._recent_alert_ts.get(key)
        if last is not None and (now - last) < self.dedup_window_sec:
            return False
        self._recent_alert_ts[key] = now
        return True

    def _emit_alert(self, robot: Robot, alert_type: str, severity: str, message: str) -> Optional[AlertRecord]:
        if not self._can_emit(robot.robot_id, alert_type):
            return None
        alert = AlertRecord.create(robot.robot_id, alert_type, severity, message)
        alert.acknowledge()
        self.alerts[alert.alert_id] = alert
        self.db.save_alert(alert)
        self.gateway.send_alert_notification(alert)
        OperationLog.create("ALERT_SVC", f"ALERT_{alert_type}", robot.robot_id, message).record(self.db)
        return alert

    def evaluate_rules(self, robot: Robot, rec: TelemetryRecord) -> List[AlertRecord]:
        emitted: List[AlertRecord] = []
        if not rec.is_abnormal(self.low_battery_threshold, self.high_temp_threshold):
            return emitted

        if rec.battery < self.low_battery_threshold:
            alrt = self._emit_alert(
                robot,
                "LOW_BATTERY",
                "WARNING",
                f"{robot.name} 电量仅剩 {rec.battery:.1f}%（低于 {self.low_battery_threshold:.0f}%），已触发自动回充",
            )
            if alrt:
                emitted.append(alrt)
            if robot.status in (RobotStatus.IDLE, RobotStatus.WORKING):
                if robot.current_task_id and robot.current_task_id in self.tasks:
                    task = self.tasks[robot.current_task_id]
                    task.abort("低电量触发自动回充中断任务")
                    self.db.save_task(task)
                robot.return_to_charge()
                self.db.save_robot(robot)

        if rec.temperature > self.high_temp_threshold or rec.sensor_fault:
            atype = "HIGH_TEMP" if rec.temperature > self.high_temp_threshold else "SENSOR_FAULT"
            msg = (
                f"{robot.name} 核心温度达到 {rec.temperature:.1f}℃（超过 {self.high_temp_threshold:.0f}℃）"
                if atype == "HIGH_TEMP"
                else f"{robot.name} 检测到激光雷达/传感器异常，已切换至故障告警状态"
            )
            alrt = self._emit_alert(robot, atype, "CRITICAL", msg)
            if alrt:
                emitted.append(alrt)
            if robot.current_task_id and robot.current_task_id in self.tasks:
                task = self.tasks[robot.current_task_id]
                task.abort(f"严重告警中断：{msg}")
                self.db.save_task(task)
            robot.current_task_id = None
            robot.mark_fault()
            self.db.save_robot(robot)

        return emitted

    def resolve_alert(self, alert_id: str, engineer_id: str, note: str = "故障已排除并复位上线") -> bool:
        alert = self.alerts.get(alert_id)
        if not alert:
            return False
        alert.resolve(engineer_id, note)
        self.db.save_alert(alert)
        robot = self.robots.get(alert.robot_id)
        if robot and robot.status == RobotStatus.FAULT:
            robot.status = RobotStatus.IDLE
            robot.temperature = min(robot.temperature, 42.0)
            self.db.save_robot(robot)
        OperationLog.create(engineer_id, "RESOLVE_ALERT", alert.alert_id, f"{alert.robot_id}: {note}").record(self.db)
        return True
