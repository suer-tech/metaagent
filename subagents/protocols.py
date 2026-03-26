"""s10 — Team protocols: shutdown and plan approval FSM."""

from __future__ import annotations
import uuid
from subagents.message_bus import MessageBus


class ProtocolManager:
    def __init__(self, bus: MessageBus):
        self.bus = bus
        self.shutdown_requests: dict[str, dict] = {}
        self.plan_requests: dict[str, dict] = {}

    def request_shutdown(self, sender: str, target: str) -> str:
        req_id = str(uuid.uuid4())[:8]
        self.shutdown_requests[req_id] = {
            "target": target,
            "status": "pending",
            "sender": sender,
        }
        self.bus.send(
            sender,
            target,
            content=f"Shutdown requested.",
            msg_type="shutdown_request",
            extra={"request_id": req_id},
        )
        return req_id

    def handle_shutdown_response(
        self, request_id: str, approve: bool, reason: str = ""
    ) -> str:
        req = self.shutdown_requests.get(request_id)
        if not req:
            return f"Unknown request: {request_id}"
        req["status"] = "approved" if approve else "rejected"
        req["reason"] = reason
        return f"Shutdown {req['status']} for {req['target']}"

    def request_plan_approval(self, sender: str, plan: str) -> str:
        req_id = str(uuid.uuid4())[:8]
        self.plan_requests[req_id] = {
            "from": sender,
            "plan": plan,
            "status": "pending",
        }
        self.bus.send(
            sender,
            "lead",
            content=plan,
            msg_type="plan_request",
            extra={"request_id": req_id},
        )
        return req_id

    def handle_plan_response(
        self, request_id: str, approve: bool, feedback: str = ""
    ) -> str:
        req = self.plan_requests.get(request_id)
        if not req:
            return f"Unknown plan request: {request_id}"
        req["status"] = "approved" if approve else "rejected"
        req["feedback"] = feedback
        target = req["from"]
        self.bus.send(
            "lead",
            target,
            content=f"Plan {req['status']}. {feedback}",
            msg_type="plan_response",
            extra={"request_id": request_id, "approve": approve},
        )
        return f"Plan {req['status']}: {feedback}"

    def get_pending_requests(self) -> dict:
        return {
            "shutdown": {
                k: v
                for k, v in self.shutdown_requests.items()
                if v["status"] == "pending"
            },
            "plan": {
                k: v for k, v in self.plan_requests.items() if v["status"] == "pending"
            },
        }
