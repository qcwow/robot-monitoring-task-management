"""ControlService implementing emergency stop & manual takeover (UC003)."""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from ..models import ControlCommand, OperationLog, Robot, RobotStatus, Task
from ..storage import Database


class ControlService:
    def __init__(
        self,
        db: Database,
        robots: Dict[str, Robot],
        tasks: Dict[str, Task],
        transport: Optional[Callable[[Robot, ControlCommand], bool]] = None,
    ) -> None:
        self.db = db
        self.robots = robots
        self.tasks = tasks
        self.transport = transport

    def _send_to_robot(self, robot: Robot, cmd: ControlCommand) -> bool:
        if self.transport is not None:
            return self.transport(robot, cmd)
        return robot.execute_command(cmd)

    def issue_emergency_stop(self, robot_id: str, operator_id: str = "OP-001") -> Dict[str, Any]:
        robot = self.robots.get(robot_id)
        if robot is None:
            return {"ok": False, "error": f"未找到机器人 {robot_id}"}

        cmd = ControlCommand.create(robot_id, operator_id, "E_STOP")
        ok = cmd.send(lambda c: self._send_to_robot(robot, c))
        self.db.save_command(cmd)

        if ok:
            if robot.current_task_id and robot.current_task_id in self.tasks:
                task = self.tasks[robot.current_task_id]
                task.abort("紧急急停触发，任务已中止")
                self.db.save_task(task)
            robot.current_task_id = None
            robot.status = RobotStatus.EMERGENCY_STOP
            self.db.save_robot(robot)
            OperationLog.create(
                operator_id,
                "EMERGENCY_STOP",
                robot.robot_id,
                f"指令 {cmd.cmd_id} 执行成功，机器人已进入紧急急停与人工接管模式",
            ).record(self.db)
            return {"ok": True, "command": cmd.to_dict(), "robot": robot.to_dict(), "mode": "MANUAL_TAKEOVER"}

        robot.mark_offline()
        self.db.save_robot(robot)
        OperationLog.create(
            operator_id,
            "EMERGENCY_STOP_TIMEOUT",
            robot.robot_id,
            f"指令 {cmd.cmd_id} 通信超时未应答，已标记为 OFFLINE 高危失联",
        ).record(self.db)
        return {"ok": False, "error": "通信超时未应答，已标记设备失联高危", "command": cmd.to_dict()}

    def release_emergency_stop(self, robot_id: str, operator_id: str = "OP-001") -> Dict[str, Any]:
        robot = self.robots.get(robot_id)
        if robot is None:
            return {"ok": False, "error": f"未找到机器人 {robot_id}"}
        cmd = ControlCommand.create(robot_id, operator_id, "RELEASE_STOP")
        ok = cmd.send(lambda c: self._send_to_robot(robot, c))
        self.db.save_command(cmd)
        if ok:
            self.db.save_robot(robot)
            OperationLog.create(
                operator_id,
                "RELEASE_EMERGENCY_STOP",
                robot.robot_id,
                "已完成现场安全确认，解除急停并恢复 IDLE",
            ).record(self.db)
            return {"ok": True, "robot": robot.to_dict()}
        return {"ok": False, "error": "当前机器人不在 EMERGENCY_STOP 状态"}

    def dispatch_return_charge(self, robot_id: str, operator_id: str = "ENG-001") -> Dict[str, Any]:
        robot = self.robots.get(robot_id)
        if robot is None:
            return {"ok": False, "error": f"未找到机器人 {robot_id}"}
        if robot.current_task_id and robot.current_task_id in self.tasks:
            task = self.tasks[robot.current_task_id]
            task.abort("调度回充，原任务中止")
            self.db.save_task(task)
        cmd = ControlCommand.create(robot_id, operator_id, "RETURN_CHARGE")
        ok = cmd.send(lambda c: self._send_to_robot(robot, c))
        self.db.save_command(cmd)
        if ok:
            self.db.save_robot(robot)
            OperationLog.create(operator_id, "DISPATCH_CHARGE", robot.robot_id, "下发返航充电指令").record(self.db)
        return {"ok": ok, "robot": robot.to_dict()}
