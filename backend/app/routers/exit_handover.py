"""分包退场交接接口：合同快照、发起退场、交接回执、签收、补记、结清和回查。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import exit_handover as domain
from app.services import service_for

router = APIRouter(prefix="/api/exit-handover", tags=["分包退场交接"])


class InitiatePayload(BaseModel):
    contract_no: str
    operator: str = ""


class ShiftPayload(BaseModel):
    contract_no: str
    shift_no: str
    crew: str = ""
    shift_date: str = ""
    period: str = "夜班"
    roster: list[str] = Field(default_factory=list)
    signed_count: int = 0
    signed_people: list[str] = Field(default_factory=list)
    is_last: bool = False
    operator: str = ""


class AdvancePayload(BaseModel):
    shift_id: int
    operator: str = ""
    note: str = ""


class ReceiptPayload(BaseModel):
    contract_no: str
    shift_id: int
    receiver: str
    operator: str = ""
    item_nos: list[str] | None = None


class ClaimPayload(BaseModel):
    receipt_no: str
    operator: str = ""


class SignoffPayload(BaseModel):
    receipt_no: str
    item_no: str
    operator: str = ""


class BackfillPayload(BaseModel):
    contract_no: str
    shift_id: int
    person: str
    work_content: str
    operator: str = ""


class ClosePayload(BaseModel):
    contract_no: str
    operator: str = ""


class ReopenPayload(BaseModel):
    contract_no: str


def _require_contract(contract_no: str) -> dict:
    snapshot = domain.contract_snapshot(contract_no)
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"分包合同 {contract_no} 不存在")
    return snapshot


@router.get("/contracts")
def list_contracts() -> dict:
    """列出所有分包合同及退场阶段，方便前端选中待退场合同。"""
    items = []
    for row in domain.store.rows(domain.CONTRACT_MODULE):
        no = row.get("合同编号")
        snapshot = domain.contract_snapshot(no) if no else None
        items.append({
            "合同编号": no,
            "分包单位": row.get("分包单位"),
            "承包范围": row.get("承包范围"),
            "合同状态": row.get("status"),
            "退场发起时间": row.get("退场发起时间"),
            "退场结清时间": row.get("退场结清时间"),
            "汇总": (snapshot or {}).get("汇总"),
        })
    return {"items": items, "total": len(items)}


@router.get("/contracts/{contract_no}")
def contract_detail(contract_no: str) -> dict:
    return _require_contract(contract_no)


@router.get("/todos")
def pending_closeout_list() -> dict:
    """分包管理里的「待收尾」列表：已由接班人领取、尚未结清的收尾工作。"""
    return {"items": domain.pending_closeouts(), "total": len(domain.pending_closeouts())}


@router.post("/initiate")
def initiate(payload: InitiatePayload) -> dict:
    snapshot, message = domain.initiate_exit(payload.contract_no, payload.operator)
    return {"ok": snapshot is not None, "message": message, "data": snapshot}


@router.post("/shifts")
def confirm_shift(payload: ShiftPayload) -> dict:
    shift, message = domain.confirm_shift(
        {
            "合同编号": payload.contract_no,
            "班次编号": payload.shift_no,
            "班组名称": payload.crew,
            "班次日期": payload.shift_date,
            "班次时段": payload.period,
            "原班名单": payload.roster,
            "收班签认人数": payload.signed_count,
            "签认人员": payload.signed_people,
            "末班": payload.is_last,
        },
        payload.operator,
    )
    return {"ok": shift is not None, "message": message, "data": shift}


@router.post("/shifts/advance")
def advance_shift(payload: AdvancePayload) -> dict:
    shift, message = domain.advance_shift(payload.shift_id, payload.operator, payload.note)
    return {"ok": shift is not None, "message": message, "data": shift}


@router.post("/receipts")
def submit_receipt(payload: ReceiptPayload) -> dict:
    receipt, message = domain.submit_receipt(
        payload.contract_no, payload.shift_id, payload.receiver,
        payload.operator, payload.item_nos,
    )
    return {"ok": receipt is not None, "message": message, "data": receipt}


@router.get("/receipts/{receipt_no}")
def receipt_detail(receipt_no: str) -> dict:
    receipt = domain._find_receipt(receipt_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"交接回执 {receipt_no} 不存在")
    return domain._receipt_view(receipt)


@router.post("/receipts/claim")
def claim_receipt(payload: ClaimPayload) -> dict:
    data, message = domain.claim_with_receipt(payload.receipt_no, payload.operator)
    return {"ok": data is not None, "message": message, "data": data}


@router.post("/signoff")
def signoff(payload: SignoffPayload) -> dict:
    receipt, message = domain.sign_item(payload.receipt_no, payload.item_no, payload.operator)
    return {"ok": receipt is not None, "message": message, "data": receipt}


@router.post("/backfill")
def backfill(payload: BackfillPayload) -> dict:
    item, message = domain.backfill_shift_work(
        payload.contract_no, payload.shift_id, payload.person,
        payload.work_content, payload.operator,
    )
    return {"ok": item is not None, "message": message, "data": item}


@router.post("/close")
def close(payload: ClosePayload) -> dict:
    snapshot, message = domain.close_contract(payload.contract_no, payload.operator)
    return {"ok": snapshot is not None, "message": message, "data": snapshot}


@router.post("/reopen")
def reopen(payload: ReopenPayload) -> dict:
    data, message = domain.reopen_receipt(payload.contract_no)
    return {"ok": data is not None, "message": message, "data": data}


# 资源路由仍按模块 key 提供查询；这里显式声明，避免被 /{module}/{entry_id} 抢先匹配。
@router.get("/modules/{module_key}")
def module_rows(module_key: str) -> dict:
    service = service_for(module_key)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module_key}")
    rows, total = service.list_entries(page=1, size=1_000_000)
    return {"items": rows, "total": total}
