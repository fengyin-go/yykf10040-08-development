"""分包管理领域服务：常规确认流程之外，退场必须走带收班交接的交接单。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.exit_handover import CONTRACT_EXITED, CONTRACT_EXITING
from app.store import store


class SubcontractorService(BaseModuleService):
    MODULE = "subcontractor"
    ENTITY = "分包管理"
    OPERATION_TERM = "确认分包"
    ACTION_HOLD = None
    LIST_FIELDS = ["分包单位", "承包范围", "进场日期", "合同编号", "退场发起时间", "退场结清时间", "负责人", "附注"]
    REQUIRED_FIELDS = ["分包单位", "承包范围", "进场日期"]
    # 「退场交接中」和「已退场」只能由退场交接服务推进，常规动作不能直接跳过去。
    STATUS_ORDER = ["草稿", "待确认", "已确认", CONTRACT_EXITING, CONTRACT_EXITED, "已撤回"]
    ACTION_RULES = {"确认分包": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") in (CONTRACT_EXITING, CONTRACT_EXITED):
            return None, (
                f"合同 {entry.get('合同编号')} 当前状态为「{entry.get('status')}」，"
                "退场请使用分包退场交接单"
            )
        return super()._run_action(entry_id, action)
