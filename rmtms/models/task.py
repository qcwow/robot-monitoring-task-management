"""Task and Waypoint domain models with UML state machine guards."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .enums import TaskStatus
from .robot import utc_now_iso


@dataclass
class Waypoint:
    waypoint_id: str
    sequence_no: int
    target_x: float
    target_y: float
    action_type: str = "INSPECT"
    reached: bool = False

    @classmethod
    def create(
        cls,
        sequence_no: int,
        target_x: float,
        target_y: float,
        action_type: str = "INSPECT",
    ) -> "Waypoint":
        return cls(
            waypoint_id=f"WP-{uuid.uuid4().hex[:6].upper()}",
            sequence_no=sequence_no,
            target_x=round(float(target_x), 2),
            target_y=round(float(target_y), 2),
            action_type=action_type,
            reached=False,
        )

    def mark_reached(self) -> None:
        self.reached = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "waypointId": self.waypoint_id,
            "sequenceNo": self.sequence_no,
            "targetX": self.target_x,
            "targetY": self.target_y,
            "actionType": self.action_type,
            "reached": self.reached,
        }


@dataclass
class Task:
    task_id: str
    title: str
    task_type: str = "IMMEDIATE"
    priority: int = 1
    status: TaskStatus = TaskStatus.PENDING
    scheduled_time: Optional[str] = None
    created_at: str = field(default_factory=utc_now_iso)
    created_by: str = "OP-001"
    assigned_robot_id: Optional[str] = None
    completed_at: Optional[str] = None
    failure_reason: Optional[str] = None
    waypoints: List[Waypoint] = field(default_factory=list)

    @classmethod
    def create(
        cls,
        title: str,
        task_type: str = "IMMEDIATE",
        priority: int = 1,
        waypoints: Optional[List[Waypoint]] = None,
        created_by: str = "OP-001",
        scheduled_time: Optional[str] = None,
    ) -> "Task":
        clean_title = title.strip()
        if not clean_title or len(clean_title) > 64:
            raise ValueError("任务标题不能为空且长度不得超过 64 字符")
        wps = list(waypoints or [])
        if not wps:
            raise ValueError("任务必须至少包含 1 个有效航点")
        return cls(
            task_id=f"TSK-{uuid.uuid4().hex[:6].upper()}",
            title=clean_title,
            task_type=task_type,
            priority=priority,
            status=TaskStatus.PENDING,
            scheduled_time=scheduled_time,
            created_at=utc_now_iso(),
            created_by=created_by,
            waypoints=wps,
        )

    def mark_assigned(self, robot_id: str) -> None:
        if self.status != TaskStatus.PENDING:
            raise ValueError(f"任务当前状态 {self.status.value} 不允许分配")
        self.assigned_robot_id = robot_id
        self.status = TaskStatus.ASSIGNED

    def start(self) -> None:
        if self.status not in (TaskStatus.ASSIGNED, TaskStatus.PAUSED):
            raise ValueError(f"任务当前状态 {self.status.value} 不允许启动/恢复")
        self.status = TaskStatus.RUNNING

    def pause(self) -> None:
        if self.status != TaskStatus.RUNNING:
            raise ValueError(f"任务当前状态 {self.status.value} 不允许暂停")
        self.status = TaskStatus.PAUSED

    def complete(self) -> None:
        if self.status != TaskStatus.RUNNING:
            raise ValueError(f"任务当前状态 {self.status.value} 不允许完成")
        self.status = TaskStatus.COMPLETED
        self.completed_at = utc_now_iso()

    def cancel(self) -> None:
        if self.status not in (TaskStatus.PENDING, TaskStatus.ASSIGNED, TaskStatus.PAUSED):
            raise ValueError(f"任务当前状态 {self.status.value} 不允许取消")
        self.status = TaskStatus.CANCELLED
        self.completed_at = utc_now_iso()

    def abort(self, reason: str = "紧急急停中止") -> None:
        if self.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.FAILED):
            return
        self.status = TaskStatus.FAILED
        self.failure_reason = reason
        self.completed_at = utc_now_iso()

    def next_waypoint(self) -> Optional[Waypoint]:
        for wp in sorted(self.waypoints, key=lambda w: w.sequence_no):
            if not wp.reached:
                return wp
        return None

    def progress(self) -> float:
        if not self.waypoints:
            return 0.0
        done = sum(1 for wp in self.waypoints if wp.reached)
        return round(done / len(self.waypoints) * 100.0, 1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "taskId": self.task_id,
            "title": self.title,
            "taskType": self.task_type,
            "priority": self.priority,
            "status": self.status.value,
            "scheduledTime": self.scheduled_time,
            "createdAt": self.created_at,
            "createdBy": self.created_by,
            "assignedRobotId": self.assigned_robot_id,
            "completedAt": self.completed_at,
            "failureReason": self.failure_reason,
            "progress": self.progress(),
            "waypoints": [wp.to_dict() for wp in self.waypoints],
        }
