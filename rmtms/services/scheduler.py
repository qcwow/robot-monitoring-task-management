"""TaskScheduler and IDispatchStrategy / NearestRobotStrategy (UC001)."""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import deque
from typing import Deque, Dict, List, Optional

from ..models import OperationLog, Robot, RobotStatus, Task, TaskStatus
from ..storage import Database


class IDispatchStrategy(ABC):
    @abstractmethod
    def select_robot(self, task: Task, candidates: List[Robot]) -> Optional[Robot]:
        """Select the optimal robot for the given task from candidate list."""


class NearestRobotStrategy(IDispatchStrategy):
    def select_robot(self, task: Task, candidates: List[Robot]) -> Optional[Robot]:
        if not candidates:
            return None
        first_wp = task.next_waypoint()
        if first_wp is None:
            return max(candidates, key=lambda r: r.battery_level)

        def distance_score(robot: Robot) -> float:
            return math.hypot(robot.pos_x - first_wp.target_x, robot.pos_y - first_wp.target_y)

        return min(candidates, key=distance_score)


class TaskScheduler:
    def __init__(
        self,
        db: Database,
        robots: Dict[str, Robot],
        tasks: Dict[str, Task],
        strategy: Optional[IDispatchStrategy] = None,
    ) -> None:
        self.db = db
        self.robots = robots
        self.tasks = tasks
        self.strategy: IDispatchStrategy = strategy or NearestRobotStrategy()
        self.pending_queue: Deque[str] = deque(
            t.task_id
            for t in sorted(tasks.values(), key=lambda x: (-x.priority, x.created_at))
            if t.status == TaskStatus.PENDING
        )

    def find_available_robots(self, min_battery: float = 20.0) -> List[Robot]:
        return [
            r
            for r in self.robots.values()
            if r.status == RobotStatus.IDLE and r.battery_level >= min_battery
        ]

    def enqueue_pending(self, task: Task) -> None:
        if task.task_id not in self.pending_queue:
            self.pending_queue.append(task.task_id)
        self.db.save_task(task)

    def dispatch_task(self, task: Task, operator_id: str = "OP-001") -> Optional[Robot]:
        self.tasks[task.task_id] = task
        candidates = self.find_available_robots()
        selected = self.strategy.select_robot(task, candidates)
        if selected is None:
            self.enqueue_pending(task)
            OperationLog.create(
                operator_id,
                "ENQUEUE_PENDING_TASK",
                task.task_id,
                f"无可用空闲机器人，任务《{task.title}》已加入待调度队列",
            ).record(self.db)
            return None

        if not selected.assign_task(task):
            self.enqueue_pending(task)
            return None

        task.mark_assigned(selected.robot_id)
        task.start()
        self.db.save_robot(selected)
        self.db.save_task(task)
        OperationLog.create(
            operator_id,
            "CREATE_AND_DISPATCH",
            task.task_id,
            f"任务《{task.title}》已调度至 {selected.robot_id}（{selected.name}）",
        ).record(self.db)
        return selected

    def try_dispatch_pending(self) -> List[str]:
        dispatched: List[str] = []
        remaining: Deque[str] = deque()
        while self.pending_queue:
            tid = self.pending_queue.popleft()
            task = self.tasks.get(tid)
            if not task or task.status != TaskStatus.PENDING:
                continue
            robot = self.dispatch_task(task, operator_id="SCHEDULER")
            if robot is not None:
                dispatched.append(tid)
            else:
                remaining.append(tid)
        self.pending_queue = remaining
        return dispatched
