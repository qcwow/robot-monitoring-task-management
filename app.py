#!/usr/bin/env python3
"""Entry point for RMTMS Web Monitoring & Task Management System."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from rmtms.models import OperationLog, Operator, RobotStatus, TaskStatus, Waypoint
from rmtms.services import (
    AlertService,
    ControlService,
    ReportService,
    TaskScheduler,
    TelemetryService,
)
from rmtms.storage import Database

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rmtms", "web")


class RMTMSApplication:
    def __init__(self, db_path: str = "rmtms.db", start_telemetry: bool = True, tick_interval: float = 1.0) -> None:
        self.db = Database(db_path)
        self.users = self.db.load_users()
        self.robots = self.db.load_robots()
        self.tasks = self.db.load_tasks()
        self.scheduler = TaskScheduler(self.db, self.robots, self.tasks)
        self.alert_service = AlertService(self.db, self.robots, self.tasks)
        self.control_service = ControlService(self.db, self.robots, self.tasks)
        self.telemetry_service = TelemetryService(
            self.db, self.robots, self.tasks, self.scheduler, self.alert_service, tick_interval=tick_interval
        )
        self.report_service = ReportService(self.db)
        if start_telemetry:
            self.telemetry_service.start()

    def dashboard_payload(self) -> Dict[str, Any]:
        robots = [r.to_dict() for r in sorted(self.robots.values(), key=lambda x: x.robot_id)]
        tasks = [t.to_dict() for t in sorted(self.tasks.values(), key=lambda x: x.created_at, reverse=True)]
        alerts = [a.to_dict() for a in self.db.load_alerts(limit=50)]
        logs = [l.to_dict() for l in self.db.load_logs(limit=60)]
        return {
            "stats": {
                "totalRobots": len(robots),
                "idleRobots": sum(1 for r in robots if r["status"] == "IDLE"),
                "workingRobots": sum(1 for r in robots if r["status"] == "WORKING"),
                "chargingRobots": sum(1 for r in robots if r["status"] == "CHARGING"),
                "faultOrStopRobots": sum(1 for r in robots if r["status"] in ("FAULT", "EMERGENCY_STOP", "OFFLINE")),
                "activeTasks": sum(1 for t in tasks if t["status"] in ("PENDING", "ASSIGNED", "RUNNING", "PAUSED")),
                "pendingTasks": len(self.scheduler.pending_queue),
                "openAlerts": sum(1 for a in alerts if not a["resolved"]),
            },
            "rules": {
                "lowBatteryThreshold": self.alert_service.low_battery_threshold,
                "highTempThreshold": self.alert_service.high_temp_threshold,
            },
            "robots": robots,
            "tasks": tasks[:30],
            "alerts": alerts,
            "logs": logs,
        }

    def close(self) -> None:
        self.telemetry_service.stop()
        self.db.close()


def make_handler(app_ctx: RMTMSApplication):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            body = self.rfile.read(length).decode("utf-8")
            return json.loads(body) if body else {}

        def _serve_static(self, rel_path: str) -> None:
            if rel_path in ("", "/"):
                rel_path = "/index.html"
            clean = os.path.normpath(rel_path.lstrip("/"))
            if clean.startswith(".."):
                self._send_json(403, {"error": "Forbidden"})
                return
            full_path = os.path.join(WEB_DIR, clean)
            if not os.path.isfile(full_path):
                self._send_json(404, {"error": "Not found"})
                return
            mime, _ = mimetypes.guess_type(full_path)
            with open(full_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            if path == "/api/dashboard":
                self._send_json(200, app_ctx.dashboard_payload())
                return
            if path == "/api/robots":
                self._send_json(200, [r.to_dict() for r in sorted(app_ctx.robots.values(), key=lambda x: x.robot_id)])
                return
            if path == "/api/tasks":
                self._send_json(200, [t.to_dict() for t in sorted(app_ctx.tasks.values(), key=lambda x: x.created_at, reverse=True)])
                return
            if path == "/api/alerts":
                rid = qs.get("robotId", [None])[0]
                self._send_json(200, [a.to_dict() for a in app_ctx.db.load_alerts(robot_id=rid)])
                return
            if path == "/api/logs":
                rid = qs.get("robotId", [None])[0]
                self._send_json(200, [l.to_dict() for l in app_ctx.db.load_logs(robot_id=rid)])
                return
            if path == "/api/reports/export":
                rid = qs.get("robotId", [None])[0]
                csv_text = ("\ufeff" + app_ctx.report_service.export_csv(robot_id=rid)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="rmtms_report.csv"')
                self.send_header("Content-Length", str(len(csv_text)))
                self.end_headers()
                self.wfile.write(csv_text)
                return
            self._serve_static(path)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._send_json(400, {"ok": False, "error": "无效的 JSON 请求体"})
                return

            if path == "/api/login":
                user = app_ctx.users.get(body.get("username", ""))
                if user and user.login(body.get("password", "")):
                    OperationLog.create(user.user_id, "USER_LOGIN", user.username, f"角色 {user.role} 登录系统").record(app_ctx.db)
                    self._send_json(200, {"ok": True, "user": user.to_dict()})
                else:
                    self._send_json(401, {"ok": False, "error": "用户名或密码错误"})
                return

            if path == "/api/tasks":
                try:
                    raw_wps = body.get("waypoints") or []
                    wps = [
                        Waypoint.create(i + 1, wp.get("x", 50), wp.get("y", 50), wp.get("actionType", "INSPECT"))
                        for i, wp in enumerate(raw_wps)
                    ]
                    op = app_ctx.users.get("operator")
                    if not isinstance(op, Operator):
                        raise RuntimeError("系统缺少默认操作员角色")
                    task = op.create_task(
                        title=str(body.get("title", "")),
                        waypoints=wps,
                        task_type=str(body.get("taskType", "IMMEDIATE")),
                        priority=int(body.get("priority", 1)),
                        scheduled_time=body.get("scheduledTime"),
                    )
                    assigned_robot = app_ctx.scheduler.dispatch_task(task, operator_id=str(body.get("operatorId", op.user_id)))
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "task": task.to_dict(),
                            "assignedRobot": assigned_robot.to_dict() if assigned_robot else None,
                            "queued": assigned_robot is None,
                        },
                    )
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/rules":
                rules = app_ctx.alert_service.update_rules(body)
                OperationLog.create("ADM-001", "CONFIG_RULES", "ALERT_RULES", json.dumps(rules, ensure_ascii=False)).record(app_ctx.db)
                self._send_json(200, {"ok": True, "rules": rules})
                return

            m = re.match(r"^/api/robots/([^/]+)/(estop|release|charge|fault)$", path)
            if m:
                rid, action = m.group(1), m.group(2)
                if action == "estop":
                    res = app_ctx.control_service.issue_emergency_stop(rid, str(body.get("operatorId", "OP-001")))
                    self._send_json(200 if res.get("ok") else 400, res)
                    return
                if action == "release":
                    res = app_ctx.control_service.release_emergency_stop(rid, str(body.get("operatorId", "OP-001")))
                    self._send_json(200 if res.get("ok") else 400, res)
                    return
                if action == "charge":
                    res = app_ctx.control_service.dispatch_return_charge(rid, str(body.get("operatorId", "ENG-001")))
                    self._send_json(200 if res.get("ok") else 400, res)
                    return
                if action == "fault":
                    ftype = str(body.get("type", "SENSOR_FAULT"))
                    if ftype == "LOW_BATTERY":
                        alrts = app_ctx.telemetry_service.push_telemetry(rid, 11.0, 40.0, False)
                    elif ftype == "HIGH_TEMP":
                        alrts = app_ctx.telemetry_service.push_telemetry(rid, 60.0, 82.0, False)
                    else:
                        alrts = app_ctx.telemetry_service.push_telemetry(rid, 60.0, 46.0, True)
                    self._send_json(200, {"ok": True, "alerts": [a.to_dict() for a in alrts]})
                    return

            m_task = re.match(r"^/api/tasks/([^/]+)/(pause|resume|cancel)$", path)
            if m_task:
                tid, action = m_task.group(1), m_task.group(2)
                task = app_ctx.tasks.get(tid)
                if not task:
                    self._send_json(404, {"ok": False, "error": "任务不存在"})
                    return
                try:
                    if action == "pause":
                        task.pause()
                    elif action == "resume":
                        task.start()
                    elif action == "cancel":
                        task.cancel()
                        if task.assigned_robot_id and task.assigned_robot_id in app_ctx.robots:
                            bot = app_ctx.robots[task.assigned_robot_id]
                            if bot.current_task_id == task.task_id:
                                bot.finish_task()
                                app_ctx.db.save_robot(bot)
                    app_ctx.db.save_task(task)
                    OperationLog.create("OP-001", f"TASK_{action.upper()}", tid, f"任务《{task.title}》状态变更为 {task.status.value}").record(app_ctx.db)
                    self._send_json(200, {"ok": True, "task": task.to_dict()})
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            m_alert = re.match(r"^/api/alerts/([^/]+)/resolve$", path)
            if m_alert:
                aid = m_alert.group(1)
                ok = app_ctx.alert_service.resolve_alert(aid, str(body.get("engineerId", "ENG-001")), str(body.get("note", "已排查并复位上线")))
                self._send_json(200 if ok else 404, {"ok": ok})
                return

            self._send_json(404, {"ok": False, "error": "未知接口"})

    return Handler


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "127.0.0.1")
    db_path = os.environ.get("RMTMS_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "rmtms.db"))
    app_ctx = RMTMSApplication(db_path=db_path, start_telemetry=True, tick_interval=1.0)
    server = ThreadingHTTPServer((host, port), make_handler(app_ctx))
    print(f"RMTMS 监控与任务管理系统已启动: http://{host}:{port}")
    print("演示账号: operator / engineer / admin （统一演示密码: 123456）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭 RMTMS 服务...")
    finally:
        server.server_close()
        app_ctx.close()


if __name__ == "__main__":
    main()
