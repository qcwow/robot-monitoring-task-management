"""User hierarchy: User, Operator, MaintenanceEngineer, Admin."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from .task import Task, Waypoint


def hash_password(raw_password: str) -> str:
    return hashlib.sha256(raw_password.encode("utf-8")).hexdigest()


@dataclass
class User:
    user_id: str
    username: str
    password_hash: str
    role: str
    is_logged_in: bool = field(default=False, init=False)

    def login(self, pwd: str) -> bool:
        ok = self.password_hash == hash_password(pwd)
        if ok:
            self.is_logged_in = True
        return ok

    def logout(self) -> None:
        self.is_logged_in = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "userId": self.user_id,
            "username": self.username,
            "role": self.role,
        }


@dataclass
class Operator(User):
    shift_group: str = "A"

    def create_task(
        self,
        title: str,
        waypoints: Optional[List["Waypoint"]] = None,
        task_type: str = "IMMEDIATE",
        priority: int = 1,
        scheduled_time: Optional[str] = None,
    ) -> "Task":
        from .task import Task

        return Task.create(
            title=title,
            task_type=task_type,
            priority=priority,
            waypoints=waypoints or [],
            created_by=self.user_id,
            scheduled_time=scheduled_time,
        )

    def trigger_emergency_stop(self, rid: str, control_service: Any) -> bool:
        result = control_service.issue_emergency_stop(rid, self.user_id)
        return bool(result.get("ok"))

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data["shiftGroup"] = self.shift_group
        return data


@dataclass
class MaintenanceEngineer(User):
    cert_level: str = "L2"

    def handle_alert(self, aid: str, alert_service: Any, note: str = "已现场排查并确认恢复") -> bool:
        return alert_service.resolve_alert(aid, self.user_id, note)

    def dispatch_charge(self, rid: str, robot_map: Dict[str, Any]) -> bool:
        robot = robot_map.get(rid)
        if robot is None:
            return False
        robot.return_to_charge()
        return True

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data["certLevel"] = self.cert_level
        return data


@dataclass
class Admin(User):
    department: str = "设备管理部"

    def register_robot(self, r: Any, registry: Dict[str, Any]) -> None:
        registry[r.robot_id] = r

    def configure_rule(self, cfg: Dict[str, Any], alert_service: Any) -> Dict[str, Any]:
        return alert_service.update_rules(cfg)

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data["department"] = self.department
        return data
