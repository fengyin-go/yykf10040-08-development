"""分包退场交接领域服务。

分包经理只能把「本合同退场前已登记班次」里「已核实」的工作交给接班人。
未核实的工作不进入交接回执，也不阻塞已有工作的收取，但会让整份合同结不清；
原班人员补记仍记在原班次上（例如 W19），不会为合同新开一个班次。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

CONTRACT_MODULE = "subcontractor"
SHIFT_MODULE = "exit_shift"
WORK_MODULE = "exit_work"
RECEIPT_MODULE = "exit_handover"
CLOSEOUT_MODULE = "exit_closeout"
WORKER_MODULE = "worker"

CONTRACT_EXITING = "退场交接中"
CONTRACT_EXITED = "已退场"
REQUIRED_GAP = 1  # 第六人的工作要隔一班才补齐


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _contract(contract_no: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(CONTRACT_MODULE) if row.get("合同编号") == contract_no),
        None,
    )


def _shift(shift_id: int) -> dict[str, Any] | None:
    return store.find(SHIFT_MODULE, shift_id)


def _work_items(*, contract_no: str | None = None, shift_id: int | None = None) -> list[dict[str, Any]]:
    rows = store.rows(WORK_MODULE)
    if contract_no is not None:
        rows = [row for row in rows if row.get("合同编号") == contract_no]
    if shift_id is not None:
        rows = [row for row in rows if row.get("班次ID") == shift_id]
    return rows


def _receipts(*, contract_no: str | None = None) -> list[dict[str, Any]]:
    rows = store.rows(RECEIPT_MODULE)
    if contract_no is not None:
        rows = [row for row in rows if row.get("合同编号") == contract_no]
    return rows


def _closeouts(*, contract_no: str | None = None) -> list[dict[str, Any]]:
    rows = store.rows(CLOSEOUT_MODULE)
    if contract_no is not None:
        rows = [row for row in rows if row.get("合同编号") == contract_no]
    return rows


def _eligible_shifts(contract: dict[str, Any]) -> list[dict[str, Any]]:
    """本合同退场前已登记的班次；退场后登记的一律不参与交接。"""
    initiated_at = contract.get("退场发起时间") or "9999-12-31T23:59:59"
    return [
        shift for shift in store.rows(SHIFT_MODULE)
        if shift.get("合同编号") == contract.get("合同编号")
        and str(shift.get("登记时间") or "") <= str(initiated_at)
    ]


def _item_view(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "工作项编号": item.get("工作项编号"),
        "工作内容": item.get("工作内容"),
        "原班人员": item.get("原班人员"),
        "核验状态": item.get("核验状态"),
        "补记": bool(item.get("补记")),
        "接收方": item.get("接收方"),
        "回执编号": item.get("回执编号"),
        "签收状态": item.get("签收状态"),
        "签收人": item.get("签收人"),
        "签收时间": item.get("签收时间"),
        "签收记录": list(item.get("签收记录") or []),
        "班次编号": item.get("班次编号"),
    }


def _receipt_view(receipt: dict[str, Any], *, detail: bool = True) -> dict[str, Any]:
    """回执视图。首次接收范围固定为第一次提交时的内容，续交只追加，不改写。"""
    first = list(receipt.get("首次工作项") or [])
    payload = {
        "id": receipt.get("id"),
        "交接单号": receipt.get("交接单号"),
        "合同编号": receipt.get("合同编号"),
        "班次ID": receipt.get("班次ID"),
        "班次编号": receipt.get("班次编号"),
        "班组名称": receipt.get("班组名称"),
        "接收方": receipt.get("接收方"),
        "状态": receipt.get("状态"),
        "提交次数": receipt.get("提交次数", 1),
        "工作项编号": list(receipt.get("工作项编号") or []),
        "首次工作项": first,
        "首次接收工作项": first,
        "创建时间": receipt.get("创建时间"),
        "更新时间": receipt.get("更新时间"),
        "领取登记编号": receipt.get("领取登记编号"),
    }
    if detail:
        payload["明细"] = [dict(line) for line in receipt.get("明细") or []]
    return payload


def _find_receipt(no: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(RECEIPT_MODULE) if row.get("交接单号") == no),
        None,
    )


def _first_scope_view(receipt: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """回执视图 + 首次接收范围；后续续交只追加，不改写首次那五项。"""
    first_no = receipt.get("交接单号")
    first = list(receipt.get("首次工作项") or [])
    by_no = {item.get("工作项编号"): item for item in items}
    view = _receipt_view(receipt)
    view["首次接收工作项"] = first
    view["首次签收工作项"] = [
        no for no in first
        if by_no.get(no, {}).get("签收状态") == "已签收"
    ]
    view["后续补入工作项"] = [
        str(item.get("工作项编号")) for item in items
        if item.get("回执编号") == first_no
        and item.get("工作项编号") not in first
    ]
    return view


def _sync_receipt_line(receipt: dict[str, Any], item: dict[str, Any]) -> None:
    """把工作项现状同步进回执明细，已存在的签收信息保持原样。"""
    lines = receipt.setdefault("明细", [])
    line = next(
        (row for row in lines if row.get("工作项编号") == item.get("工作项编号")),
        None,
    )
    values = {
        "工作项编号": item.get("工作项编号"),
        "工作内容": item.get("工作内容"),
        "原班人员": item.get("原班人员"),
        "核验状态": item.get("核验状态"),
        "补记": bool(item.get("补记")),
        "接收方": item.get("接收方"),
        "签收状态": item.get("签收状态"),
        "签收人": item.get("签收人"),
        "签收时间": item.get("签收时间"),
        "签收记录": list(item.get("签收记录") or []),
    }
    if line is None:
        lines.append(values)
    else:
        # 签收记录一旦产生就保留，重复提交交接单不能重新生成签收。
        existing_signoffs = list(line.get("签收记录") or [])
        values["签收记录"] = existing_signoffs or values["签收记录"]
        if line.get("签收状态") == "已签收":
            values["签收状态"] = "已签收"
            values["签收人"] = line.get("签收人")
            values["签收时间"] = line.get("签收时间")
        line.update(values)
    nos = [row.get("工作项编号") for row in lines if row.get("工作项编号")]
    receipt["工作项编号"] = nos


def _closeout_line(receipt: dict[str, Any], item: dict[str, Any], receiver: str) -> None:
    rows = store.rows(CLOSEOUT_MODULE)
    line = next(
        (
            row for row in rows
            if row.get("回执编号") == receipt.get("交接单号")
            and row.get("工作项编号") == item.get("工作项编号")
        ),
        None,
    )
    if line is None:
        line = {
            "id": _next_id(rows),
            "收尾编号": f"CLS-{receipt.get('合同编号')}-{len(rows) + 1:03d}",
            "合同编号": receipt.get("合同编号"),
            "回执编号": receipt.get("交接单号"),
            "工作项编号": item.get("工作项编号"),
            "工作内容": item.get("工作内容"),
            "班组名称": receipt.get("班组名称"),
            "接收方": receiver,
            "状态": "待签收" if receipt.get("领取登记编号") else "待领取",
            "创建时间": _now(),
        }
        rows.append(line)
    line.update({
        "工作内容": item.get("工作内容"),
        "接收方": receiver,
        "核验状态": item.get("核验状态"),
        "签收状态": item.get("签收状态"),
        "更新时间": _now(),
    })
    if item.get("签收状态") == "已签收":
        line["状态"] = "已签收"
    elif receipt.get("领取登记编号"):
        line["状态"] = "待签收"
    elif line.get("状态") == "待签收":
        line["状态"] = "待领取"


def _closeout_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "收尾编号": row.get("收尾编号"),
        "合同编号": row.get("合同编号"),
        "回执编号": row.get("回执编号"),
        "工作项编号": row.get("工作项编号"),
        "工作内容": row.get("工作内容"),
        "班组名称": row.get("班组名称"),
        "接收方": row.get("接收方"),
        "核验状态": row.get("核验状态"),
        "签收状态": row.get("签收状态"),
        "状态": row.get("状态"),
    }


def _backfill_state(contract: dict[str, Any], shift: dict[str, Any] | None) -> dict[str, Any]:
    if shift is None:
        return {"allowed": False, "gap": 0, "required_gap": REQUIRED_GAP,
                "reason": "未找到本合同退场前登记的班次"}
    gap = int(shift.get("间隔班次", 0) or 0)
    if contract.get("status") != CONTRACT_EXITING:
        reason = "合同不在退场交接中，不能补记"
    elif gap < REQUIRED_GAP:
        reason = f"{shift.get('班次编号')} 需隔 {REQUIRED_GAP} 班后才能补记（当前已隔 {gap} 班）"
    else:
        reason = ""
    return {
        "allowed": not reason,
        "gap": gap,
        "required_gap": REQUIRED_GAP,
        "reason": reason,
    }


def contract_snapshot(contract_no: str) -> dict[str, Any] | None:
    contract = _contract(contract_no)
    if contract is None:
        return None
    shifts = _eligible_shifts(contract)
    items = _work_items(contract_no=contract_no)
    receipts = _receipts(contract_no=contract_no)
    closeouts = _closeouts(contract_no=contract_no)
    verified = [item for item in items if item.get("核验状态") == "已核实"]
    unverified = [item for item in items if item.get("核验状态") != "已核实"]
    unsigned = [item for item in verified if item.get("签收状态") != "已签收"]
    first_shift = shifts[0] if shifts else None
    backfill = _backfill_state(contract, first_shift)
    first_receipt = min(receipts, key=lambda row: int(row.get("id", 0)), default=None)
    receipts_view = [_receipt_view(receipt) for receipt in receipts]
    first_scope: dict[str, Any] | None = None
    if first_receipt is not None:
        first_no = first_receipt.get("交接单号")
        for index, view in enumerate(receipts_view):
            if view.get("交接单号") == first_no:
                # 首次接收范围固定为第一次提交时的五项，后续续交只追加，不改写。
                scope = _first_scope_view(first_receipt, items)
                receipts_view[index] = scope
                first_scope = scope
                break
    blockers: list[str] = []
    if contract.get("status") == CONTRACT_EXITING:
        if unverified:
            blockers.append(
                "尚有未核实工作项：" + "、".join(
                    f"{item.get('工作项编号')}（{item.get('原班人员')}）" for item in unverified
                )
            )
        if unsigned:
            blockers.append(
                "尚有未签收工作项：" + "、".join(
                    f"{item.get('工作项编号')}" for item in unsigned
                )
            )
        if not items:
            blockers.append("本合同退场前没有可结清的工作项")
    else:
        blockers.append("合同尚未发起退场交接")
    shift_views = []
    for shift in shifts:
        shift_items = _work_items(shift_id=int(shift["id"]))
        shift_views.append({
            "id": shift.get("id"),
            "班次编号": shift.get("班次编号"),
            "班组名称": shift.get("班组名称"),
            "班次日期": shift.get("班次日期"),
            "班次时段": shift.get("班次时段"),
            "状态": shift.get("状态"),
            "原班名单": list(shift.get("原班名单") or []),
            "收班签认人数": shift.get("收班签认人数"),
            "签认人员": list(shift.get("签认人员") or []),
            "末班": bool(shift.get("末班")),
            "登记时间": shift.get("登记时间"),
            "间隔班次": shift.get("间隔班次", 0),
            "工作项数": len(shift_items),
            "已核实数": sum(1 for item in shift_items if item.get("核验状态") == "已核实"),
            "已签收数": sum(1 for item in shift_items if item.get("签收状态") == "已签收"),
        })
    return {
        "合同编号": contract_no,
        "分包单位": contract.get("分包单位"),
        "合同状态": contract.get("status"),
        "退场发起时间": contract.get("退场发起时间"),
        "退场结清时间": contract.get("退场结清时间"),
        "退场经办人": contract.get("退场经办人"),
        "班次": shift_views,
        "工作项": [_item_view(item) for item in items],
        "交接单": receipts_view,
        "待收尾": [_closeout_view(row) for row in closeouts],
        "汇总": {
            "工作项总数": len(items),
            "已核实": len(verified),
            "未核实": len(unverified),
            "已签收": sum(1 for item in verified if item.get("签收状态") == "已签收"),
            "未签收": len(unsigned),
            "可交接已核实": len([
                item for item in verified if not item.get("接收方")
            ]),
        },
        "动作": {
            "可发起退场": contract.get("status") == "已确认",
            "可交接已核实工作": bool(verified) and contract.get("status") == CONTRACT_EXITING,
            "可结清": contract.get("status") == CONTRACT_EXITING and not blockers,
            "结清阻塞项": blockers,
            "补记": backfill,
            "未核实项": [item.get("工作项编号") for item in unverified],
            "未签收项": [item.get("工作项编号") for item in unsigned],
            "首次接收工作项": list((first_scope or {}).get("首次接收工作项") or []),
        },
    }


def initiate_exit(contract_no: str, operator: str = "") -> tuple[dict[str, Any] | None, str]:
    with store.edit_many(CONTRACT_MODULE, SHIFT_MODULE):
        contract = _contract(contract_no)
        if contract is None:
            return None, f"分包合同 {contract_no} 不存在"
        if contract.get("status") == CONTRACT_EXITING:
            return contract_snapshot(contract_no), "退场交接已发起，无需重复发起"
        if contract.get("status") == CONTRACT_EXITED:
            return contract_snapshot(contract_no), "合同已退场，可通过重新打开交接单查阅"
        if contract.get("status") != "已确认":
            return None, f"合同当前状态为「{contract.get('status')}」，不能发起退场"
        shifts = _eligible_shifts(contract)
        if not shifts:
            return None, "本合同没有退场前已登记的班次，不能发起退场交接"
        contract["status"] = CONTRACT_EXITING
        contract["pending"] = True
        contract["退场发起时间"] = _now()
        contract["退场经办人"] = operator
        contract["退场发起状态"] = contract.get("退场发起前状态", "已确认")
        for shift in shifts:
            if shift.get("状态") in ("已收班", "待交接"):
                shift["状态"] = "待交接"
        return contract_snapshot(contract_no), f"已发起 {contract_no} 的分包退场交接"


def advance_shift(shift_id: int, operator: str = "", note: str = "") -> tuple[dict[str, Any] | None, str]:
    """登记一班已经过去，仅用于满足原班补记的隔班条件，不新建合同班次。"""
    with store.edit_many(SHIFT_MODULE):
        shift = _shift(shift_id)
        if shift is None:
            return None, f"班次 {shift_id} 不存在"
        shift["间隔班次"] = int(shift.get("间隔班次", 0) or 0) + 1
        shift["隔班登记"] = note or f"已隔 {shift['间隔班次']} 班"
        shift["隔班登记人"] = operator
        shift["隔班登记时间"] = _now()
        return dict(shift), (
            f"{shift.get('班次编号')} 已登记隔 {shift['间隔班次']} 班，"
            "原班第六人的工作可以补记了"
        )


def confirm_shift(values: dict[str, Any], operator: str = "") -> tuple[dict[str, Any] | None, str]:
    """为合同确认新班次；已进入退场流程的合同不再接受新班次。"""
    contract_no = str(values.get("合同编号") or "").strip()
    shift_no = str(values.get("班次编号") or "").strip()
    if not contract_no or not shift_no:
        return None, "合同编号和班次编号不能为空"
    with store.edit_many(CONTRACT_MODULE, SHIFT_MODULE):
        contract = _contract(contract_no)
        if contract is None:
            return None, f"分包合同 {contract_no} 不存在"
        if contract.get("status") in (CONTRACT_EXITING, CONTRACT_EXITED):
            return None, f"{contract_no} 已进入退场流程，不能新确认班次"
        existing = [
            shift for shift in store.rows(SHIFT_MODULE)
            if shift.get("合同编号") == contract_no
        ]
        if any(shift.get("班次编号") == shift_no for shift in existing):
            return None, f"{contract_no} 已有班次 {shift_no}，不能重复确认"
        if any(shift.get("末班") for shift in existing):
            return None, f"{contract_no} 已登记末班，不能新确认班次"
        rows = store.rows(SHIFT_MODULE)
        shift = {
            "id": _next_id(rows),
            "合同编号": contract_no,
            "班次编号": shift_no,
            "班组名称": values.get("班组名称"),
            "班次日期": values.get("班次日期"),
            "班次时段": values.get("班次时段", "夜班"),
            "原班名单": list(values.get("原班名单") or []),
            "收班签认人数": values.get("收班签认人数", 0),
            "签认人员": list(values.get("签认人员") or []),
            "状态": "已收班",
            "末班": bool(values.get("末班")),
            "登记时间": _now(),
            "间隔班次": 0,
            "操作人": operator,
        }
        rows.append(shift)
        return dict(shift), f"{contract_no} 已确认班次 {shift_no}"


def submit_receipt(
    contract_no: str,
    shift_id: int,
    receiver: str,
    operator: str = "",
    item_nos: list[str] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """提交/续交分包退场交接回执，只接收已核实的原班工作。"""
    receiver = str(receiver or "").strip()
    if not receiver:
        return None, "接收方不能为空"
    with store.edit_many(
        CONTRACT_MODULE, SHIFT_MODULE, WORK_MODULE, RECEIPT_MODULE, CLOSEOUT_MODULE,
    ):
        contract = _contract(contract_no)
        if contract is None:
            return None, f"分包合同 {contract_no} 不存在"
        if contract.get("status") != CONTRACT_EXITING:
            return None, f"合同当前状态为「{contract.get('status')}」，不能提交交接单"
        shift = _shift(int(shift_id))
        if shift is None:
            return None, f"班次 {shift_id} 不存在"
        if shift.get("合同编号") != contract_no:
            return None, "只能接收本合同退场前已登记的班次，不能使用其他合同的班次"
        if str(shift.get("登记时间") or "") > str(contract.get("退场发起时间") or "9999"):
            return None, "该班次在退场发起之后登记，不能纳入交接"
        if shift.get("状态") == "已结清":
            return None, "该班次已结清，不能再提交交接"
        all_items = _work_items(shift_id=int(shift["id"]))
        by_no = {item.get("工作项编号"): item for item in all_items}
        if item_nos:
            requested: list[dict[str, Any]] = []
            for no in item_nos:
                item = by_no.get(no)
                if item is None:
                    return None, f"工作项 {no} 不属于班次 {shift.get('班次编号')}"
                if item.get("核验状态") != "已核实":
                    return None, f"工作项 {no} 尚未核实，不能纳入交接"
                if item.get("接收方") and item.get("接收方") != receiver:
                    return None, (
                        f"工作项 {no} 已由 {item.get('接收方')} 接收，同一项工作只能有一个有效接收方"
                    )
                requested.append(item)
        else:
            # 未指定的工作仍按原班名单顺序纳入；一个接收方一种工作只有一行。
            requested = [
                item for item in all_items
                if item.get("核验状态") == "已核实"
                and (not item.get("接收方") or item.get("接收方") == receiver)
            ]
        if not requested:
            return None, "该班次没有可交接的已核实工作项"
        receipts = store.rows(RECEIPT_MODULE)
        receipt = next(
            (
                row for row in receipts
                if row.get("合同编号") == contract_no
                and row.get("班次ID") == int(shift["id"])
                and row.get("接收方") == receiver
            ),
            None,
        )
        if receipt is None:
            seq = int(contract.get("交接单序号", 0) or 0) + 1
            contract["交接单序号"] = seq
            receipt = {
                "id": _next_id(receipts),
                "交接单号": f"HOR-{contract_no}-{seq:03d}",
                "合同编号": contract_no,
                "班次ID": int(shift["id"]),
                "班次编号": shift.get("班次编号"),
                "班组名称": shift.get("班组名称"),
                "接收方": receiver,
                "状态": "待领取",
                "提交次数": 1,
                "工作项编号": [],
                "明细": [],
                "创建时间": _now(),
                "更新时间": _now(),
                "操作人": operator,
            }
            receipts.append(receipt)
            shift["首次交接完成"] = True
        else:
            receipt["提交次数"] = int(receipt.get("提交次数", 1) or 1) + 1
            receipt["更新时间"] = _now()
        if "首次工作项" not in receipt:
            receipt["首次工作项"] = [item.get("工作项编号") for item in requested]
        for item in requested:
            item["接收方"] = receiver
            item["回执编号"] = receipt["交接单号"]
            item.setdefault("首次回执编号", receipt["交接单号"])
            if item.get("签收状态") != "已签收":
                item["签收状态"] = "待签收"
            _sync_receipt_line(receipt, item)
        shift["状态"] = "已交接" if shift.get("状态") != "已结清" else shift.get("状态")
        shift["交接回执"] = sorted(set(list(shift.get("交接回执") or []) + [receipt["交接单号"]]))
        return _receipt_view(receipt), (
            f"{receipt['交接单号']} 已接收 {len(receipt.get('工作项编号') or [])} 项已核实工作"
        )


def claim_with_receipt(
    receipt_no: str, operator: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """班组登记凭交接回执领取实际能接的收尾工作，并补登原班。"""
    with store.edit_many(
        CONTRACT_MODULE, SHIFT_MODULE, WORK_MODULE, RECEIPT_MODULE,
        CLOSEOUT_MODULE, WORKER_MODULE,
    ):
        receipt = _find_receipt(receipt_no)
        if receipt is None:
            return None, f"交接回执 {receipt_no} 不存在"
        if receipt.get("领取登记编号"):
            return {
                "回执": _receipt_view(receipt),
                "班组登记": next(
                    (
                        row for row in store.rows(WORKER_MODULE)
                        if row.get("登记编号") == receipt.get("领取登记编号")
                    ),
                    None,
                ),
                "待收尾": [_closeout_view(row) for row in _closeouts(
                    contract_no=receipt.get("合同编号"))],
            }, f"{receipt_no} 已领取过，登记编号 {receipt.get('领取登记编号')}"
        shift = _shift(int(receipt.get("班次ID") or 0))
        if shift is None:
            return None, "回执对应的班次不存在"
        items = [
            item for item in _work_items(shift_id=int(shift["id"]))
            if item.get("回执编号") == receipt_no
        ]
        if not items:
            return None, "回执没有可领取的工作项"
        unverified = [item for item in items if item.get("核验状态") != "已核实"]
        if unverified:
            return None, (
                "回执含未核实工作项："
                + "、".join(item.get("工作项编号") for item in unverified)
                + "，不能领取"
            )
        rows = store.rows(WORKER_MODULE)
        roster = list(shift.get("原班名单") or [])
        worker = {
            "id": _next_id(rows),
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "班组名称": shift.get("班组名称"),
            "值班日期": shift.get("班次日期"),
            "出勤人数": len(roster),
            "工作内容": "、".join(str(item.get("工作内容")) for item in items),
            "登记编号": receipt_no,
            "负责人": receipt.get("接收方"),
            "附注": f"凭分包退场交接回执 {receipt_no} 领取收尾工作并补登原班",
            "回执编号": receipt_no,
            "合同编号": receipt.get("合同编号"),
            "班次编号": shift.get("班次编号"),
            "原班名单": roster,
            "领取人": operator or receipt.get("接收方"),
        }
        rows.append(worker)
        receipt["领取登记编号"] = receipt_no
        receipt["状态"] = "已领取"
        receipt["领取时间"] = _now()
        receipt["领取人"] = operator or receipt.get("接收方")
        for item in items:
            _closeout_line(receipt, item, str(receipt.get("接收方")))
        # 同一交接单下补记进回执、尚未进待收尾列表的工作，也在领取时一并给出。
        for item in _work_items(shift_id=int(shift["id"])):
            if item.get("回执编号") == receipt_no and item.get("签收状态") != "已接收":
                _closeout_line(receipt, item, str(receipt.get("接收方")))
        return {
            "回执": _receipt_view(receipt),
            "班组登记": worker,
            "待收尾": [_closeout_view(row) for row in _closeouts(
                contract_no=receipt.get("合同编号"))],
        }, f"{receipt_no} 已领取 {len(items)} 项收尾工作并补登原班 {len(roster)} 人"


def sign_item(
    receipt_no: str, item_no: str, operator: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """接班人逐项签收已接收的工作；签收一次即留痕，不重复生成。"""
    with store.edit_many(WORK_MODULE, RECEIPT_MODULE, CLOSEOUT_MODULE, SHIFT_MODULE):
        receipt = _find_receipt(receipt_no)
        if receipt is None:
            return None, f"交接回执 {receipt_no} 不存在"
        item = next(
            (
                row for row in _work_items(shift_id=int(receipt.get("班次ID") or 0))
                if row.get("工作项编号") == item_no
            ),
            None,
        )
        if item is None:
            return None, f"工作项 {item_no} 不在回执 {receipt_no} 对应班次中"
        if item.get("回执编号") != receipt_no:
            return None, f"工作项 {item_no} 不属于回执 {receipt_no}"
        if item.get("核验状态") != "已核实":
            return None, f"工作项 {item_no} 尚未核实，不能签收"
        if item.get("接收方") != receipt.get("接收方"):
            return None, (
                f"工作项 {item_no} 的接收方为 {item.get('接收方')}，"
                "同一项工作只能有一个有效接收方"
            )
        if item.get("签收状态") == "已签收":
            return None, f"工作项 {item_no} 已由 {item.get('签收人')} 签收，不能重复签收"
        if not receipt.get("领取登记编号"):
            return None, f"请先凭回执 {receipt_no} 到班组登记领取收尾工作，再逐项签收"
        # 签收人就是回执上的唯一接收方；经办人只做留痕，不能替换接收方。
        signer = str(receipt.get("接收方") or "")
        signed_at = _now()
        record = {
            "签收人": signer,
            "签收时间": signed_at,
            "回执编号": receipt_no,
            "工作项编号": item_no,
            "经办人": operator or signer,
        }
        item["签收状态"] = "已签收"
        item["签收人"] = signer
        item["签收时间"] = signed_at
        item.setdefault("签收记录", []).append(record)
        _sync_receipt_line(receipt, item)
        receipt["更新时间"] = signed_at
        for line in receipt.get("明细") or []:
            if line.get("工作项编号") == item_no:
                line["签收记录"] = list(item.get("签收记录") or [])
        closeout = next(
            (
                row for row in store.rows(CLOSEOUT_MODULE)
                if row.get("回执编号") == receipt_no
                and row.get("工作项编号") == item_no
            ),
            None,
        )
        if closeout is not None:
            closeout.update({
                "状态": "已签收",
                "签收状态": "已签收",
                "签收人": signer,
                "签收时间": signed_at,
                "更新时间": signed_at,
            })
        if all(
            line.get("签收状态") == "已签收"
            for line in receipt.get("明细") or []
        ):
            receipt["状态"] = "已结清"
        return _receipt_view(receipt), f"{item_no} 已由 {signer} 签收"


def backfill_shift_work(
    contract_no: str,
    shift_id: int,
    person: str,
    work_content: str,
    operator: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """隔一班后补齐原班第六人的工作，仍归在原班次，不新开班次。"""
    person = str(person or "").strip()
    work_content = str(work_content or "").strip()
    if not person or not work_content:
        return None, "原班人员和补记工作内容不能为空"
    with store.edit_many(
        CONTRACT_MODULE, SHIFT_MODULE, WORK_MODULE, RECEIPT_MODULE, CLOSEOUT_MODULE,
    ):
        contract = _contract(contract_no)
        if contract is None:
            return None, f"分包合同 {contract_no} 不存在"
        if contract.get("status") != CONTRACT_EXITING:
            return None, f"合同当前状态为「{contract.get('status')}」，不能补记"
        shift = _shift(int(shift_id))
        if shift is None or shift.get("合同编号") != contract_no:
            return None, "补记只能落在本合同退场前登记的班次上"
        if str(shift.get("登记时间") or "") > str(contract.get("退场发起时间") or "9999"):
            return None, "该班次在退场发起之后登记，不能补记"
        if person not in list(shift.get("原班名单") or []):
            return None, f"{person} 不在 {shift.get('班次编号')} 的原班名单中，不能补记"
        state = _backfill_state(contract, shift)
        if not state["allowed"]:
            return None, state["reason"]
        items = _work_items(shift_id=int(shift["id"]))
        item = next(
            (
                row for row in items
                if row.get("原班人员") == person
                and row.get("核验状态") != "已核实"
            ),
            None,
        )
        if item is None:
            already = next(
                (
                    row for row in items
                    if row.get("原班人员") == person and row.get("补记")
                ),
                None,
            )
            if already is not None:
                return None, f"{person} 在 {shift.get('班次编号')} 的工作已补记并核实，不能重复补记"
            if not any(row.get("原班人员") == person for row in items):
                return None, f"{person} 在 {shift.get('班次编号')} 没有待补记的工作项"
        if item is not None and item.get("签收状态") == "已签收":
            return None, f"{person} 的工作已签收，不能重新生成"
        if item is not None:
            item.update({
                "工作内容": work_content,
                "核验状态": "已核实",
                "补记": True,
                "核验人": operator or "接班人",
                "核实时间": _now(),
            })
            _backfill_to_receipts(item)
        else:
            rows = store.rows(WORK_MODULE)
            seq = len([
                row for row in rows
                if row.get("合同编号") == contract_no
                and row.get("班次编号") == shift.get("班次编号")
            ]) + 1
            item = {
                "id": _next_id(rows),
                "工作项编号": f"{shift.get('班次编号')}-{seq:02d}",
                "合同编号": contract_no,
                "班次ID": int(shift["id"]),
                "班次编号": shift.get("班次编号"),
                "班组名称": shift.get("班组名称"),
                "工作内容": work_content,
                "原班人员": person,
                "核验状态": "已核实",
                "补记": True,
                "接收方": None,
                "回执编号": None,
                "签收状态": "待接收",
                "签收记录": [],
                "核验人": operator or "接班人",
                "核实时间": _now(),
                "创建时间": _now(),
            }
            rows.append(item)
        receipt = next(
            (
                row for row in store.rows(RECEIPT_MODULE)
                if row.get("合同编号") == contract_no
                and row.get("班次ID") == int(shift["id"])
            ),
            None,
        )
        if receipt is not None:
            item["接收方"] = receipt.get("接收方")
            item["回执编号"] = receipt.get("交接单号")
            item["签收状态"] = "待签收"
            _backfill_to_receipts(item)
            if receipt.get("领取登记编号"):
                _closeout_line(receipt, item, str(receipt.get("接收方")))
        # 只补这一项，前五项签收记录保持原样，不回写也不重建。
        return _item_view(item), (
            f"{person} 在 {shift.get('班次编号')} 的工作已补记并核实"
            f"（已隔 {shift.get('间隔班次', 0)} 班）"
        )


def _backfill_to_receipts(item: dict[str, Any]) -> None:
    """补记只更新原回执里尚未签收的那一行，不重建整张明细。"""
    for receipt in store.rows(RECEIPT_MODULE):
        if receipt.get("交接单号") != item.get("回执编号"):
            continue
        line = next(
            (
                row for row in receipt.get("明细") or []
                if row.get("工作项编号") == item.get("工作项编号")
            ),
            None,
        )
        if line is None:
            line = {
                "工作项编号": item.get("工作项编号"),
                "工作内容": item.get("工作内容"),
                "原班人员": item.get("原班人员"),
                "核验状态": item.get("核验状态"),
                "补记": True,
                "接收方": item.get("接收方"),
                "签收状态": "待签收",
                "签收人": None,
                "签收时间": None,
                "签收记录": [],
            }
            receipt.setdefault("明细", []).append(line)
            nos = [row.get("工作项编号") for row in receipt["明细"] if row.get("工作项编号")]
            receipt["工作项编号"] = nos
        elif line.get("签收状态") != "已签收":
            line.update({
                "工作内容": item.get("工作内容"),
                "核验状态": item.get("核验状态"),
                "补记": True,
            })
        receipt["更新时间"] = _now()


def close_contract(contract_no: str, operator: str = "") -> tuple[dict[str, Any] | None, str]:
    with store.edit_many(
        CONTRACT_MODULE, SHIFT_MODULE, WORK_MODULE, RECEIPT_MODULE, CLOSEOUT_MODULE,
    ):
        contract = _contract(contract_no)
        if contract is None:
            return None, f"分包合同 {contract_no} 不存在"
        if contract.get("status") == CONTRACT_EXITED:
            return contract_snapshot(contract_no), f"{contract_no} 已退场"
        if contract.get("status") != CONTRACT_EXITING:
            return None, f"合同当前状态为「{contract.get('status')}」，不能结清退场"
        shifts = _eligible_shifts(contract)
        if not shifts:
            return None, "本合同退场前没有已登记班次，不能结清"
        items: list[dict[str, Any]] = []
        for shift in shifts:
            items.extend(_work_items(shift_id=int(shift["id"])))
        unverified = [item for item in items if item.get("核验状态") != "已核实"]
        if unverified:
            return None, (
                "尚有未核实工作项："
                + "、".join(
                    f"{item.get('工作项编号')}（{item.get('原班人员')}）"
                    for item in unverified
                )
                + "，不能提前显示已退场"
            )
        unsigned = [item for item in items if item.get("签收状态") != "已签收"]
        if unsigned:
            return None, (
                "尚有未签收工作项："
                + "、".join(str(item.get("工作项编号")) for item in unsigned)
                + "，不能结清"
            )
        if not items:
            return None, "没有可结清的工作项"
        closed_at = _now()
        contract["status"] = CONTRACT_EXITED
        contract["pending"] = False
        contract["退场结清时间"] = closed_at
        contract["退场经办人"] = operator or contract.get("退场经办人")
        for shift in shifts:
            shift["状态"] = "已结清"
            shift["结清时间"] = closed_at
        for receipt in _receipts(contract_no=contract_no):
            receipt["状态"] = "已结清"
            receipt["结清时间"] = closed_at
        for line in _closeouts(contract_no=contract_no):
            line["状态"] = "已结清"
            line["结清时间"] = closed_at
        return contract_snapshot(contract_no), f"{contract_no} 已结清并退场"


def reopen_receipt(contract_no: str) -> tuple[dict[str, Any] | None, str]:
    """从已退场状态重新打开交接单，只回查首次接收内容，不改动签收记录。"""
    with store.edit_many(RECEIPT_MODULE):
        contract = _contract(contract_no)
        if contract is None:
            return None, f"分包合同 {contract_no} 不存在"
        if contract.get("status") != CONTRACT_EXITED:
            return None, f"合同当前状态为「{contract.get('status')}」，不存在可重新打开的退场交接单"
        receipts = sorted(
            _receipts(contract_no=contract_no),
            key=lambda row: (row.get("创建时间") or "", int(row.get("id", 0))),
        )
        if not receipts:
            return None, f"{contract_no} 没有交接单可回查"
        now = _now()
        for receipt in receipts:
            receipt["重新打开时间"] = now
            receipt["查阅次数"] = int(receipt.get("查阅次数", 0) or 0) + 1
        first = receipts[0]
        all_items = _work_items(contract_no=contract_no)
        return {
            "合同编号": contract_no,
            "合同状态": contract.get("status"),
            "退场结清时间": contract.get("退场结清时间"),
            "重新打开时间": now,
            "首次交接": _first_scope_view(first, all_items),
            "全部交接单": [_first_scope_view(receipt, all_items) for receipt in receipts],
            "待收尾": [_closeout_view(row) for row in _closeouts(contract_no=contract_no)],
        }, f"已从退场状态重新打开 {contract_no} 的交接单，首次回执 {first.get('交接单号')}"


def pending_closeouts(contract_no: str | None = None) -> list[dict[str, Any]]:
    rows = _closeouts(contract_no=contract_no) if contract_no else _closeouts()
    return [_closeout_view(row) for row in rows]


# —— 通用资源路由使用的模块服务：让四个退场相关的数据表也能被统一查询 ——

class ExitShiftModuleService(BaseModuleService):
    MODULE = SHIFT_MODULE
    ENTITY = "退场班次"
    LIST_FIELDS = ["合同编号", "班次编号", "班组名称", "班次日期", "班次时段", "状态", "登记时间"]
    REQUIRED_FIELDS = ["合同编号", "班次编号", "班组名称"]
    STATUS_ORDER = ["待交接", "已交接", "已结清", "已撤回"]
    ACTION_RULES = {}


class ExitWorkModuleService(BaseModuleService):
    MODULE = WORK_MODULE
    ENTITY = "退场工作项"
    LIST_FIELDS = ["工作项编号", "合同编号", "班次编号", "工作内容", "原班人员", "核验状态", "签收状态"]
    REQUIRED_FIELDS = ["工作项编号", "合同编号", "班次编号", "工作内容"]
    STATUS_ORDER = ["未核实", "已核实", "已签收", "已撤回"]
    ACTION_RULES = {}


class ExitHandoverModuleService(BaseModuleService):
    MODULE = RECEIPT_MODULE
    ENTITY = "退场交接回执"
    LIST_FIELDS = ["交接单号", "合同编号", "班次编号", "班组名称", "接收方", "状态", "创建时间"]
    REQUIRED_FIELDS = ["合同编号", "班次编号", "接收方"]
    STATUS_ORDER = ["待领取", "已领取", "已结清", "已撤回"]
    ACTION_RULES = {}


class ExitCloseoutModuleService(BaseModuleService):
    MODULE = CLOSEOUT_MODULE
    ENTITY = "退场待收尾"
    LIST_FIELDS = ["收尾编号", "合同编号", "回执编号", "工作项编号", "工作内容", "接收方", "状态"]
    REQUIRED_FIELDS = ["合同编号", "回执编号", "工作项编号"]
    STATUS_ORDER = ["待领取", "待签收", "已签收", "已结清"]
    ACTION_RULES = {}
