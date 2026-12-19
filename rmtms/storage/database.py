"""SQLite persistence layer for RMTMS."""
from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any, Dict, List, Optional

from ..models import (
    Admin,
    AlertRecord,
    ControlCommand,
    MaintenanceEngineer,
    OperationLog,
    Operator,
    Robot,
    RobotStatus,
    Task,
    TaskStatus,
    TelemetryRecord,
    User,
    Waypoint,
    hash_password,
)


class Database:
    def __init__(self, db_path: str = "rmtms.db") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self.init_schema()
        self.seed_defaults()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    extra_json TEXT DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS robots (
                    robot_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    model TEXT NOT NULL,
                    battery_level REAL NOT NULL,
                    temperature REAL NOT NULL,
                    cpu_usage REAL NOT NULL,
                    pos_x REAL NOT NULL,
                    pos_y REAL NOT NULL,
                    speed REAL NOT NULL,
                    status TEXT NOT NULL,
                    current_task_id TEXT,
                    charge_station_x REAL NOT NULL,
                    charge_station_y REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    scheduled_time TEXT,
                    created_at TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    assigned_robot_id TEXT,
                    completed_at TEXT,
                    failure_reason TEXT
                );
                CREATE TABLE IF NOT EXISTS waypoints (
                    waypoint_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    sequence_no INTEGER NOT NULL,
                    target_x REAL NOT NULL,
                    target_y REAL NOT NULL,
                    action_type TEXT NOT NULL,
                    reached INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS telemetry_records (
                    record_id TEXT PRIMARY KEY,
                    robot_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    battery REAL NOT NULL,
                    temperature REAL NOT NULL,
                    cpu_usage REAL NOT NULL,
                    pos_x REAL NOT NULL,
                    pos_y REAL NOT NULL,
                    speed REAL NOT NULL,
                    sensor_fault INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS alert_records (
                    alert_id TEXT PRIMARY KEY,
                    robot_id TEXT NOT NULL,
                    alert_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    resolved INTEGER NOT NULL DEFAULT 0,
                    resolved_by TEXT,
                    resolution_note TEXT,
                    resolved_at TEXT
                );
                CREATE TABLE IF NOT EXISTS control_commands (
                    cmd_id TEXT PRIMARY KEY,
                    robot_id TEXT NOT NULL,
                    operator_id TEXT NOT NULL,
                    cmd_type TEXT NOT NULL,
                    issued_at TEXT NOT NULL,
                    ack_status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS operation_logs (
                    log_id TEXT PRIMARY KEY,
                    operator_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def seed_defaults(self) -> None:
        with self._lock:
            user_count = self._conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if user_count == 0:
                defaults = [
                    ("OP-001", "operator", hash_password("123456"), "OPERATOR", json.dumps({"shift_group": "A班"})),
                    ("ENG-001", "engineer", hash_password("123456"), "ENGINEER", json.dumps({"cert_level": "L3"})),
                    ("ADM-001", "admin", hash_password("123456"), "ADMIN", json.dumps({"department": "自动化中心"})),
                ]
                self._conn.executemany(
                    "INSERT INTO users (user_id, username, password_hash, role, extra_json) VALUES (?, ?, ?, ?, ?)",
                    defaults,
                )
            robot_count = self._conn.execute("SELECT COUNT(*) FROM robots").fetchone()[0]
            if robot_count == 0:
                robots = [
                    ("AGV-01", "一号巡检机器人", "AMR-X300", 92.0, 38.5, 22.0, 15.0, 20.0, 0.0, "IDLE", None, 10.0, 12.0),
                    ("AGV-02", "二号巡检机器人", "AMR-X300", 84.0, 40.2, 25.0, 45.0, 70.0, 0.0, "IDLE", None, 10.0, 30.0),
                    ("AGV-03", "三号搬运机器人", "AGV-P500", 68.0, 41.0, 28.0, 78.0, 32.0, 0.0, "IDLE", None, 10.0, 50.0),
                    ("AGV-04", "四号安防机器人", "SEC-R200", 54.0, 39.4, 21.0, 62.0, 82.0, 0.0, "IDLE", None, 10.0, 68.0),
                    ("AGV-05", "五号备用机器人", "AMR-X300", 42.0, 35.2, 16.0, 10.0, 85.0, 0.0, "CHARGING", None, 10.0, 85.0),
                ]
                self._conn.executemany(
                    """
                    INSERT INTO robots (
                        robot_id, name, model, battery_level, temperature, cpu_usage,
                        pos_x, pos_y, speed, status, current_task_id, charge_station_x, charge_station_y
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    robots,
                )
            self._conn.commit()

    def load_users(self) -> Dict[str, User]:
        users: Dict[str, User] = {}
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users").fetchall()
        for row in rows:
            extra = json.loads(row["extra_json"] or "{}")
            role = row["role"]
            if role == "OPERATOR":
                u: User = Operator(
                    row["user_id"], row["username"], row["password_hash"], role, extra.get("shift_group", "A班")
                )
            elif role == "ENGINEER":
                u = MaintenanceEngineer(
                    row["user_id"], row["username"], row["password_hash"], role, extra.get("cert_level", "L2")
                )
            else:
                u = Admin(
                    row["user_id"], row["username"], row["password_hash"], role, extra.get("department", "系统部")
                )
            users[u.username] = u
        return users

    def load_robots(self) -> Dict[str, Robot]:
        robots: Dict[str, Robot] = {}
        with self._lock:
            rows = self._conn.execute("SELECT * FROM robots ORDER BY robot_id").fetchall()
        for r in rows:
            bot = Robot(
                robot_id=r["robot_id"],
                name=r["name"],
                model=r["model"],
                battery_level=r["battery_level"],
                temperature=r["temperature"],
                cpu_usage=r["cpu_usage"],
                pos_x=r["pos_x"],
                pos_y=r["pos_y"],
                speed=r["speed"],
                status=RobotStatus(r["status"]),
                current_task_id=r["current_task_id"],
                charge_station_x=r["charge_station_x"],
                charge_station_y=r["charge_station_y"],
                trail=[{"x": r["pos_x"], "y": r["pos_y"]}],
            )
            robots[bot.robot_id] = bot
        return robots

    def save_robot(self, r: Robot) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO robots (
                    robot_id, name, model, battery_level, temperature, cpu_usage,
                    pos_x, pos_y, speed, status, current_task_id, charge_station_x, charge_station_y
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(robot_id) DO UPDATE SET
                    name=excluded.name,
                    model=excluded.model,
                    battery_level=excluded.battery_level,
                    temperature=excluded.temperature,
                    cpu_usage=excluded.cpu_usage,
                    pos_x=excluded.pos_x,
                    pos_y=excluded.pos_y,
                    speed=excluded.speed,
                    status=excluded.status,
                    current_task_id=excluded.current_task_id
                """,
                (
                    r.robot_id,
                    r.name,
                    r.model,
                    r.battery_level,
                    r.temperature,
                    r.cpu_usage,
                    r.pos_x,
                    r.pos_y,
                    r.speed,
                    r.status.value,
                    r.current_task_id,
                    r.charge_station_x,
                    r.charge_station_y,
                ),
            )
            self._conn.commit()

    def load_tasks(self) -> Dict[str, Task]:
        tasks: Dict[str, Task] = {}
        with self._lock:
            t_rows = self._conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
            w_rows = self._conn.execute("SELECT * FROM waypoints ORDER BY task_id, sequence_no").fetchall()
        wp_map: Dict[str, List[Waypoint]] = {}
        for w in w_rows:
            wp_map.setdefault(w["task_id"], []).append(
                Waypoint(
                    waypoint_id=w["waypoint_id"],
                    sequence_no=w["sequence_no"],
                    target_x=w["target_x"],
                    target_y=w["target_y"],
                    action_type=w["action_type"],
                    reached=bool(w["reached"]),
                )
            )
        for t in t_rows:
            task = Task(
                task_id=t["task_id"],
                title=t["title"],
                task_type=t["task_type"],
                priority=t["priority"],
                status=TaskStatus(t["status"]),
                scheduled_time=t["scheduled_time"],
                created_at=t["created_at"],
                created_by=t["created_by"],
                assigned_robot_id=t["assigned_robot_id"],
                completed_at=t["completed_at"],
                failure_reason=t["failure_reason"],
                waypoints=wp_map.get(t["task_id"], []),
            )
            tasks[task.task_id] = task
        return tasks

    def save_task(self, t: Task) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO tasks (
                    task_id, title, task_type, priority, status, scheduled_time,
                    created_at, created_by, assigned_robot_id, completed_at, failure_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    title=excluded.title,
                    task_type=excluded.task_type,
                    priority=excluded.priority,
                    status=excluded.status,
                    scheduled_time=excluded.scheduled_time,
                    assigned_robot_id=excluded.assigned_robot_id,
                    completed_at=excluded.completed_at,
                    failure_reason=excluded.failure_reason
                """,
                (
                    t.task_id,
                    t.title,
                    t.task_type,
                    t.priority,
                    t.status.value,
                    t.scheduled_time,
                    t.created_at,
                    t.created_by,
                    t.assigned_robot_id,
                    t.completed_at,
                    t.failure_reason,
                ),
            )
            for wp in t.waypoints:
                self._conn.execute(
                    """
                    INSERT INTO waypoints (
                        waypoint_id, task_id, sequence_no, target_x, target_y, action_type, reached
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(waypoint_id) DO UPDATE SET
                        reached=excluded.reached
                    """,
                    (
                        wp.waypoint_id,
                        t.task_id,
                        wp.sequence_no,
                        wp.target_x,
                        wp.target_y,
                        wp.action_type,
                        int(wp.reached),
                    ),
                )
            self._conn.commit()

    def save_telemetry(self, rec: TelemetryRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO telemetry_records (
                    record_id, robot_id, timestamp, battery, temperature, cpu_usage,
                    pos_x, pos_y, speed, sensor_fault
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.record_id,
                    rec.robot_id,
                    rec.timestamp,
                    rec.battery,
                    rec.temperature,
                    rec.cpu_usage,
                    rec.pos_x,
                    rec.pos_y,
                    rec.speed,
                    int(rec.sensor_fault),
                ),
            )
            # Keep table bounded for long-running local demos
            self._conn.execute(
                """
                DELETE FROM telemetry_records WHERE record_id NOT IN (
                    SELECT record_id FROM telemetry_records ORDER BY timestamp DESC LIMIT 500
                )
                """
            )
            self._conn.commit()

    def save_alert(self, a: AlertRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO alert_records (
                    alert_id, robot_id, alert_type, severity, message, occurred_at,
                    acknowledged, resolved, resolved_by, resolution_note, resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(alert_id) DO UPDATE SET
                    acknowledged=excluded.acknowledged,
                    resolved=excluded.resolved,
                    resolved_by=excluded.resolved_by,
                    resolution_note=excluded.resolution_note,
                    resolved_at=excluded.resolved_at
                """,
                (
                    a.alert_id,
                    a.robot_id,
                    a.alert_type,
                    a.severity,
                    a.message,
                    a.occurred_at,
                    int(a.acknowledged),
                    int(a.resolved),
                    a.resolved_by,
                    a.resolution_note,
                    a.resolved_at,
                ),
            )
            self._conn.commit()

    def load_alerts(self, robot_id: Optional[str] = None, limit: int = 100) -> List[AlertRecord]:
        with self._lock:
            if robot_id:
                rows = self._conn.execute(
                    "SELECT * FROM alert_records WHERE robot_id=? ORDER BY occurred_at DESC LIMIT ?",
                    (robot_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM alert_records ORDER BY occurred_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            AlertRecord(
                alert_id=r["alert_id"],
                robot_id=r["robot_id"],
                alert_type=r["alert_type"],
                severity=r["severity"],
                message=r["message"],
                occurred_at=r["occurred_at"],
                acknowledged=bool(r["acknowledged"]),
                resolved=bool(r["resolved"]),
                resolved_by=r["resolved_by"],
                resolution_note=r["resolution_note"],
                resolved_at=r["resolved_at"],
            )
            for r in rows
        ]

    def save_command(self, cmd: ControlCommand) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO control_commands (
                    cmd_id, robot_id, operator_id, cmd_type, issued_at, ack_status
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cmd_id) DO UPDATE SET ack_status=excluded.ack_status
                """,
                (cmd.cmd_id, cmd.robot_id, cmd.operator_id, cmd.cmd_type, cmd.issued_at, cmd.ack_status),
            )
            self._conn.commit()

    def save_log(self, log: OperationLog) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO operation_logs (log_id, operator_id, action, target_id, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (log.log_id, log.operator_id, log.action, log.target_id, log.detail, log.created_at),
            )
            self._conn.commit()

    def load_logs(self, robot_id: Optional[str] = None, limit: int = 120) -> List[OperationLog]:
        with self._lock:
            if robot_id:
                rows = self._conn.execute(
                    "SELECT * FROM operation_logs WHERE target_id=? OR detail LIKE ? ORDER BY created_at DESC LIMIT ?",
                    (robot_id, f"%{robot_id}%", limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM operation_logs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            OperationLog(
                log_id=r["log_id"],
                operator_id=r["operator_id"],
                action=r["action"],
                target_id=r["target_id"],
                detail=r["detail"],
                created_at=r["created_at"],
            )
            for r in rows
        ]
