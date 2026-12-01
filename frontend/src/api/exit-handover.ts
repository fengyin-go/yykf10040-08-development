/** 分包退场交接的请求封装：合同、班次、回执、签收、补记、结清与回查。 */

export type ExitWorkItem = {
  id: number
  工作项编号: string
  工作内容: string
  原班人员: string
  核验状态: string
  补记: boolean
  接收方: string | null
  回执编号: string | null
  签收状态: string
  签收人: string | null
  签收时间: string | null
  签收记录: { 签收人: string; 签收时间: string; 回执编号: string; 工作项编号: string }[]
  班次编号: string
}

export type ExitShift = {
  id: number
  班次编号: string
  班组名称: string
  班次日期: string
  班次时段: string
  状态: string
  原班名单: string[]
  收班签认人数: number
  签认人员: string[]
  末班: boolean
  登记时间: string
  间隔班次: number
  工作项数: number
  已核实数: number
  已签收数: number
}

export type ExitReceipt = {
  id: number
  交接单号: string
  班次ID: number
  班次编号: string
  班组名称: string
  接收方: string
  状态: string
  提交次数: number
  工作项编号: string[]
  首次工作项: string[]
  首次接收工作项: string[]
  明细: {
    工作项编号: string
    工作内容: string
    原班人员: string
    核验状态: string
    补记: boolean
    接收方: string
    签收状态: string
    签收人: string | null
    签收时间: string | null
    签收记录: unknown[]
  }[]
  领取登记编号?: string | null
}

export type ExitCloseout = {
  收尾编号: string
  合同编号: string
  回执编号: string
  工作项编号: string
  工作内容: string
  接收方: string
  签收状态: string
  状态: string
}

export type ContractSnapshot = {
  合同编号: string
  分包单位: string
  合同状态: string
  退场发起时间: string | null
  退场结清时间: string | null
  班次: ExitShift[]
  工作项: ExitWorkItem[]
  交接单: ExitReceipt[]
  待收尾: ExitCloseout[]
  汇总: Record<string, number>
  动作: {
    可发起退场: boolean
    可交接已核实工作: boolean
    可结清: boolean
    结清阻塞项: string[]
    补记: { allowed: boolean; gap: number; required_gap: number; reason: string }
    未核实项: string[]
    未签收项: string[]
    首次接收工作项: string[]
  }
}

export type ExitResponse<T> = { ok: boolean; message: string; data: T }

async function call<T>(method: string, path: string, body?: unknown): Promise<ExitResponse<T>> {
  const response = await fetch(`/api/exit-handover${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    throw new Error(detail?.detail ?? `接口返回 ${response.status}`)
  }
  return (await response.json()) as ExitResponse<T>
}

export const listContracts = () =>
  call<{ 合同编号: string; 分包单位: string; 合同状态: string }[]>('GET', '/contracts')
export const loadContract = (contractNo: string) =>
  call<ContractSnapshot>('GET', `/contracts/${contractNo}`)
export const initiateExit = (contractNo: string, operator: string) =>
  call<ContractSnapshot>('POST', '/initiate', { contract_no: contractNo, operator })
export const submitReceipt = (
  contractNo: string,
  shiftId: number,
  receiver: string,
  itemNos: string[] | null,
) => call<ExitReceipt>('POST', '/receipts', {
  contract_no: contractNo,
  shift_id: shiftId,
  receiver,
  item_nos: itemNos,
})
export const claimReceipt = (receiptNo: string) =>
  call<{ 回执: ExitReceipt; 班组登记: Record<string, unknown>; 待收尾: ExitCloseout[] }>(
    'POST', '/receipts/claim', { receipt_no: receiptNo },
  )
export const signItem = (receiptNo: string, itemNo: string) =>
  call<ExitReceipt>('POST', '/signoff', { receipt_no: receiptNo, item_no: itemNo })
export const advanceShift = (shiftId: number) =>
  call<Record<string, unknown>>('POST', '/shifts/advance', { shift_id: shiftId })
export const backfillWork = (
  contractNo: string,
  shiftId: number,
  person: string,
  workContent: string,
) => call<ExitWorkItem>('POST', '/backfill', {
  contract_no: contractNo,
  shift_id: shiftId,
  person,
  work_content: workContent,
})
export const closeContract = (contractNo: string) =>
  call<ContractSnapshot>('POST', '/close', { contract_no: contractNo })
export const reopenHandover = (contractNo: string) =>
  call<Record<string, unknown>>('POST', '/reopen', { contract_no: contractNo })
export const loadTodos = () =>
  call<ExitCloseout[]>('GET', '/todos')
