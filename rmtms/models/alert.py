"""AlertRecord, ControlCommand, and OperationLog models."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from .robot import utc_now_iso


@dataclass
class AlertRecord:
    alert_id: str
    robot_id: str
    alert_type: str
    severity: str
    message: str
    occurred_at: str = field(default_factory=utc_now_iso)
    acknowledged: bool = False
    resolved: bool = False
    resolved_by: Optional[str] = None
    resolution_note: Optional[str] = None
    resolved_at: Optional[str] = None

    @classmethod
    def create(cls, robot_id: str, alert_type: str, severity: str, message: str) -> "AlertRecord":
        return cls(
            alert_id=f"ALT-{uuid.uuid4().hex[:6].upper()}",
            robot_id=robot_id,
            alert_type=alert_type,
            severity=severity,
            message=message,
            occurred_at=utc_now_iso(),
        )

    def acknowledge(self) -> None:
        self.acknowledged = True

    def resolve(self, engineer_id: str = "ENG-001", note: str = "") -> None:
        self.acknowledged = True
        self.resolved = True
        self.resolved_by = engineer_id
        self.resolution_note = note
        self.resolved_at = utc_now_iso()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "alertId": self.alert_id,
            "robotId": self.robot_id,
            "alertType": self.alert_type,
            "severity": self.severity,
            "message": self.message,
            "occurredAt": self.occurred_at,
            "acknowledged": self.acknowledged,
            "resolved": self.resolved,
            "resolvedBy": self.resolved_by,
            "resolutionNote": self.resolution_note,
            "resolvedAt": self.resolved_at,
        }


@dataclass
class ControlCommand:
    cmd_id: str
    robot_id: str
    operator_id: str
    cmd_type: str
    issued_at: str = field(default_factory=utc_now_iso)
    ack_status: str = "PENDING"

    @classmethod
    def create(cls, robot_id: str, operator_id: str, cmd_type: str) -> "ControlCommand":
        return cls(
            cmd_id=f"CMD-{uuid.uuid4().hex[:8].upper()}",
            robot_id=robot_id,
            operator_id=operator_id,
            cmd_type=cmd_type,
            issued_at=utc_now_iso(),
        )

    def send(self, transport: Callable[["ControlCommand"], bool]) -> bool:
        try:
            ok = transport(self)
            if ok and self.ack_status == "PENDING":
                self.ack_status = "ACK_OK"
            elif not ok and self.ack_status == "PENDING":
                self.ack_status = "TIMEOUT"
            return ok
        except TimeoutError:
            self.ack_status = "TIMEOUT"
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmdId": self.cmd_id,
            "robotId": self.robot_id,
            "operatorId": self.operator_id,
            "cmdType": self.cmd_type,
            "issuedAt": self.issued_at,
            "ackStatus": self.ack_status,
        }


@dataclass
class OperationLog:
    log_id: str
    operator_id: str
    action: str
    target_id: str
    detail: str = ""
    created_at: str = field(default_factory=utc_now_iso)

    @classmethod
    def create(cls, operator_id: str, action: str, target_id: str, detail: str = "") -> "OperationLog":
        return cls(
            log_id=f"LOG-{uuid.uuid4().hex[:8].upper()}",
            operator_id=operator_id,
            action=action,
            target_id=target_id,
            detail=detail,
            created_at=utc_now_iso(),
        )

    def record(self, sink: Any) -> None:
        sink.save_log(self)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "logId": self.log_id,
            "operatorId": self.operator_id,
            "action": self.action,
            "targetId": self.target_id,
            "detail": self.detail,
            "createdAt": self.created_at,
        }
