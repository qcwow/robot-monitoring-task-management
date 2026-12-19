"""ReportService and ExportEngine for logs & CSV report export."""
from __future__ import annotations

import csv
import io
from typing import Any, Dict, Optional

from ..storage import Database


class ExportEngine:
    def generate_csv(self, report_data: Dict[str, Any]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["类别", "记录编号", "时间(UTC)", "操作人/机器人", "类型/动作", "目标/严重级别", "详情"])
        for log in report_data["logs"]:
            writer.writerow([
                "操作日志",
                log["logId"],
                log["createdAt"],
                log["operatorId"],
                log["action"],
                log["targetId"],
                log["detail"],
            ])
        for alrt in report_data["alerts"]:
            writer.writerow([
                "告警记录",
                alrt["alertId"],
                alrt["occurredAt"],
                alrt["robotId"],
                alrt["alertType"],
                alrt["severity"],
                alrt["message"],
            ])
        return buf.getvalue()


class ReportService:
    def __init__(self, db: Database, exporter: Optional[ExportEngine] = None) -> None:
        self.db = db
        self.exporter = exporter or ExportEngine()

    def fetch_report_data(self, robot_id: Optional[str] = None) -> Dict[str, Any]:
        logs = [l.to_dict() for l in self.db.load_logs(robot_id=robot_id, limit=200)]
        alerts = [a.to_dict() for a in self.db.load_alerts(robot_id=robot_id, limit=200)]
        return {
            "summary": {
                "logCount": len(logs),
                "alertCount": len(alerts),
                "openAlertCount": sum(1 for a in alerts if not a["resolved"]),
            },
            "logs": logs,
            "alerts": alerts,
        }

    def export_csv(self, robot_id: Optional[str] = None) -> str:
        data = self.fetch_report_data(robot_id=robot_id)
        return self.exporter.generate_csv(data)
