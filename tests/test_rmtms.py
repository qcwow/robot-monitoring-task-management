"""Comprehensive unit and HTTP API tests covering UC001, UC002, UC003 and UML state machines."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

from app import RMTMSApplication, make_handler
from rmtms.models import RobotStatus, TaskStatus, Waypoint


class TestRMTMS(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.app = RMTMSApplication(db_path=self._tmp.name, start_telemetry=False)

    def tearDown(self) -> None:
        self.app.close()
        if os.path.exists(self._tmp.name):
            os.remove(self._tmp.name)

    def test_uc001_nearest_robot_dispatch_and_queueing(self) -> None:
        op = self.app.users["operator"]
        # Target near AGV-01 (15, 20)
        t1 = op.create_task("A区巡检", [Waypoint.create(1, 16, 21)])
        assigned = self.app.scheduler.dispatch_task(t1, op.user_id)
        self.assertIsNotNone(assigned)
        self.assertEqual(assigned.robot_id, "AGV-01")
        self.assertEqual(t1.status, TaskStatus.RUNNING)
        self.assertEqual(assigned.status, RobotStatus.WORKING)

        # Occupy remaining idle robots (AGV-02, AGV-03, AGV-04)
        for idx in range(3):
            tx = op.create_task(f"并发任务-{idx}", [Waypoint.create(1, 50, 50)])
            self.assertIsNotNone(self.app.scheduler.dispatch_task(tx, op.user_id))

        # Now no idle robots remain (AGV-05 is CHARGING) -> must enqueue PENDING
        t_wait = op.create_task("排队任务", [Waypoint.create(1, 30, 30)])
        self.assertIsNone(self.app.scheduler.dispatch_task(t_wait, op.user_id))
        self.assertEqual(t_wait.status, TaskStatus.PENDING)
        self.assertIn(t_wait.task_id, self.app.scheduler.pending_queue)

    def test_uc002_telemetry_alerts_and_auto_charge(self) -> None:
        bot = self.app.robots["AGV-01"]
        alerts = self.app.telemetry_service.push_telemetry(bot.robot_id, battery=10.0, temperature=40.0)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].alert_type, "LOW_BATTERY")
        self.assertEqual(bot.status, RobotStatus.CHARGING)
        # Dedup check within 60 seconds
        dup = self.app.telemetry_service.push_telemetry(bot.robot_id, battery=9.5, temperature=41.0)
        self.assertEqual(len(dup), 0)

        # High temperature critical fault + engineer resolve
        bot2 = self.app.robots["AGV-02"]
        f_alerts = self.app.telemetry_service.push_telemetry(bot2.robot_id, battery=60.0, temperature=83.0)
        self.assertEqual(f_alerts[0].severity, "CRITICAL")
        self.assertEqual(bot2.status, RobotStatus.FAULT)
        eng = self.app.users["engineer"]
        self.assertTrue(eng.handle_alert(f_alerts[0].alert_id, self.app.alert_service))
        self.assertEqual(bot2.status, RobotStatus.IDLE)

    def test_uc003_emergency_stop_abort_and_release(self) -> None:
        op = self.app.users["operator"]
        task = op.create_task("紧急测试任务", [Waypoint.create(1, 80, 80)])
        bot = self.app.scheduler.dispatch_task(task, op.user_id)
        self.assertIsNotNone(bot)
        res = self.app.control_service.issue_emergency_stop(bot.robot_id, op.user_id)
        self.assertTrue(res["ok"])
        self.assertEqual(bot.status, RobotStatus.EMERGENCY_STOP)
        self.assertEqual(task.status, TaskStatus.FAILED)

        # Cannot auto-dispatch to EMERGENCY_STOP robot
        self.assertNotIn(bot, self.app.scheduler.find_available_robots())
        rel = self.app.control_service.release_emergency_stop(bot.robot_id, op.user_id)
        self.assertTrue(rel["ok"])
        self.assertEqual(bot.status, RobotStatus.IDLE)

    def test_task_state_machine_and_completion(self) -> None:
        op = self.app.users["operator"]
        t = op.create_task("状态机测试", [Waypoint.create(1, 15, 20)])
        bot = self.app.scheduler.dispatch_task(t, op.user_id)
        self.assertEqual(t.status, TaskStatus.RUNNING)
        t.pause()
        self.assertEqual(t.status, TaskStatus.PAUSED)
        t.start()
        self.assertEqual(t.status, TaskStatus.RUNNING)
        # Step telemetry -> AGV-01 is already at (15, 20) so completes immediately
        self.app.telemetry_service.step()
        self.assertEqual(t.status, TaskStatus.COMPLETED)
        self.assertEqual(bot.status, RobotStatus.IDLE)
        # Completed task cannot be cancelled
        with self.assertRaises(ValueError):
            t.cancel()

    def test_http_api_end_to_end(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/dashboard") as resp:
                self.assertEqual(resp.status, 200)
                dash = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(dash["stats"]["totalRobots"], 5)

            req = Request(
                f"http://127.0.0.1:{port}/api/tasks",
                data=json.dumps({"title": "API巡检", "waypoints": [{"x": 20, "y": 25}]}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req) as resp:
                self.assertEqual(resp.status, 200)
                created = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(created["ok"])
                rid = created["assignedRobot"]["robotId"]

            estop_req = Request(
                f"http://127.0.0.1:{port}/api/robots/{rid}/estop",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(estop_req) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode("utf-8"))["mode"], "MANUAL_TAKEOVER")

            with urlopen(f"http://127.0.0.1:{port}/api/reports/export") as resp:
                self.assertEqual(resp.status, 200)
                csv_text = resp.read().decode("utf-8")
                self.assertIn("CREATE_AND_DISPATCH", csv_text)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
