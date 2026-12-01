<template>
  <section class="exit-page" data-testid="exit-handover">
    <header class="page-head">
      <div>
        <h2>分包退场交接</h2>
        <p class="page-desc">
          分包经理按待退场合同下已登记的班次办理退场，签一份退场交接回执交给班组接手未关事项。
        </p>
      </div>
      <div class="page-actions">
        <select v-model="selected" data-testid="contract-select" @change="loadSelected">
          <option v-for="item in contracts" :key="item.合同编号" :value="item.合同编号">
            {{ item.合同编号 }} · {{ item.分包单位 }} · {{ item.合同状态 }}
          </option>
        </select>
        <button
          class="btn primary"
          data-testid="initiate-exit"
          type="button"
          :disabled="!snapshot?.动作.可发起退场"
          @click="onInitiate"
        >
          发起退场交接
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" data-testid="notice">{{ notice }}</p>
    <p v-if="!snapshot" class="empty-state">选择一份分包合同后办理退场交接。</p>

    <template v-else>
      <div class="stat-row">
        <article v-for="card in summaryCards" :key="card.label" class="stat-card">
          <span class="stat-label">{{ card.label }}</span>
          <strong class="stat-value" :data-testid="`sum-${card.label}`">{{ card.value }}</strong>
        </article>
      </div>

      <p class="status-legend">
        <span data-testid="contract-status">合同状态：{{ snapshot.合同状态 }}</span>
        <span v-if="snapshot.退场发起时间">退场发起：{{ snapshot.退场发起时间 }}</span>
        <span v-if="snapshot.退场结清时间">退场结清：{{ snapshot.退场结清时间 }}</span>
      </p>

      <p v-if="snapshot.动作.结清阻塞项.length" class="blocker" data-testid="blockers">
        整班结清还差：{{ snapshot.动作.结清阻塞项.join('；') }}
      </p>
      <p v-if="snapshot.动作.补记.reason" class="hint" data-testid="backfill-hint">
        {{ snapshot.动作.补记.reason }}
      </p>

      <h3>本合同退场前登记的班次</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>班次编号</th><th>班组名称</th><th>班次日期</th><th>状态</th>
              <th>原班名单</th><th>收班签认</th><th>工作项 / 已核实 / 已签收</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="shift in snapshot.班次"
              :key="shift.id"
              :data-testid="`shift-${shift.班次编号}`"
            >
              <td>{{ shift.班次编号 }}<span v-if="shift.末班">（末班）</span></td>
              <td>{{ shift.班组名称 }}</td>
              <td>{{ shift.班次日期 }}</td>
              <td>{{ shift.状态 }}</td>
              <td>{{ shift.原班名单.join('、') }}</td>
              <td>{{ shift.收班签认人数 }} / {{ shift.原班名单.length }}</td>
              <td>{{ shift.工作项数 }} / {{ shift.已核实数 }} / {{ shift.已签收数 }}</td>
              <td class="row-actions">
                <button
                  class="link"
                  type="button"
                  :data-testid="`advance-${shift.班次编号}`"
                  @click="onAdvance(shift.id)"
                >
                  登记隔一班
                </button>
                <button
                  v-for="person in pendingRoster(shift)"
                  :key="person"
                  class="link"
                  type="button"
                  :data-testid="`backfill-${shift.班次编号}-${person}`"
                  @click="onBackfill(shift.id, person)"
                >
                  补记 {{ person }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <h3>退场交接回执</h3>
      <div class="ledger">
        <label class="filter-item">
          <span>接收方</span>
          <input v-model="receiver" data-testid="receiver" placeholder="接班班组 / 接班人" />
        </label>
        <label class="filter-item">
          <span>班次</span>
          <select v-model.number="receiptShift" data-testid="receipt-shift">
            <option v-for="shift in snapshot.班次" :key="shift.id" :value="shift.id">
              {{ shift.班次编号 }} · {{ shift.班组名称 }}
            </option>
          </select>
        </label>
        <button class="btn primary" data-testid="submit-receipt" type="button" @click="onSubmitReceipt">
          提交交接回执（接收已核实工作）
        </button>
      </div>

      <table class="data-table">
        <thead>
          <tr>
            <th>工作项</th><th>原班人员</th><th>工作内容</th><th>核验</th>
            <th>接收方</th><th>回执</th><th>签收</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in snapshot.工作项"
            :key="item.id"
            :data-testid="`work-${item.工作项编号}`"
            :data-verified="item.核验状态"
          >
            <td>{{ item.工作项编号 }}<span v-if="item.补记">（补记）</span></td>
            <td>{{ item.原班人员 }}</td>
            <td>{{ item.工作内容 }}</td>
            <td>{{ item.核验状态 }}</td>
            <td>{{ item.接收方 ?? '—' }}</td>
            <td>{{ item.回执编号 ?? '—' }}</td>
            <td>{{ item.签收状态 }}</td>
            <td class="row-actions">
              <button
                v-if="item.回执编号 && item.签收状态 !== '已签收'"
                class="link"
                type="button"
                :data-testid="`sign-${item.工作项编号}`"
                @click="onSign(item.回执编号, item.工作项编号)"
              >
                逐项签收
              </button>
            </td>
          </tr>
        </tbody>
      </table>

      <h3>交接单</h3>
      <article
        v-for="receipt in snapshot.交接单"
        :key="receipt.交接单号"
        class="receipt-card"
        :data-testid="`receipt-${receipt.交接单号}`"
      >
        <header>
          <strong>{{ receipt.交接单号 }}</strong>
          <span>{{ receipt.班次编号 }} · {{ receipt.班组名称 }} · 接收方 {{ receipt.接收方 }}</span>
          <span class="tag">{{ receipt.状态 }}</span>
          <span class="hint">第 {{ receipt.提交次数 }} 次提交</span>
        </header>
        <p class="hint">
          首次接收：{{ receipt.首次接收工作项.join('、') || '—' }}
          ｜已签收：{{ signedOf(receipt).join('、') || '—' }}
          ｜后续补入：{{ addedLater(receipt).join('、') || '—' }}
        </p>
        <div class="row-actions">
          <button
            class="link"
            type="button"
            :data-testid="`claim-${receipt.交接单号}`"
            @click="onClaim(receipt.交接单号)"
          >
            班组凭回执领取收尾工作
          </button>
        </div>
      </article>

      <h3>分包管理 · 待收尾</h3>
      <table class="data-table">
        <thead>
          <tr><th>收尾编号</th><th>回执</th><th>工作项</th><th>工作内容</th><th>接收方</th><th>状态</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in snapshot.待收尾" :key="row.收尾编号" :data-testid="`todo-${row.工作项编号}`">
            <td>{{ row.收尾编号 }}</td><td>{{ row.回执编号 }}</td><td>{{ row.工作项编号 }}</td>
            <td>{{ row.工作内容 }}</td><td>{{ row.接收方 }}</td><td>{{ row.状态 }}</td>
          </tr>
          <tr v-if="!snapshot.待收尾.length"><td colspan="6" class="empty-state">暂无待收尾工作</td></tr>
        </tbody>
      </table>

      <div class="page-actions ledger-actions">
        <button
          class="btn"
          data-testid="close-contract"
          type="button"
          :disabled="!snapshot.动作.可结清"
          @click="onClose"
        >
          整班结清并退场
        </button>
        <button class="btn" data-testid="reopen" type="button" @click="onReopen">
          从已退场重新打开交接单
        </button>
      </div>

      <pre v-if="trace" class="trace" data-testid="trace">{{ trace }}</pre>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  advanceShift,
  backfillWork,
  claimReceipt,
  closeContract,
  initiateExit,
  listContracts,
  loadContract,
  reopenHandover,
  signItem,
  submitReceipt,
  type ContractSnapshot,
  type ExitReceipt,
  type ExitShift,
} from '@/api/exit-handover'

const contracts = ref<{ 合同编号: string; 分包单位: string; 合同状态: string }[]>([])
const selected = ref('HT60')
const snapshot = ref<ContractSnapshot | null>(null)
const receiver = ref('接班人-林峰')
const receiptShift = ref(1)
const errorMessage = ref('')
const notice = ref('')
const trace = ref('')

const summaryCards = computed(() => {
  const s = snapshot.value?.汇总 ?? {}
  return [
    { label: '工作项', value: s['工作项总数'] ?? 0 },
    { label: '已核实', value: s['已核实'] ?? 0 },
    { label: '已签收', value: s['已签收'] ?? 0 },
    { label: '未核实', value: s['未核实'] ?? 0 },
  ]
})

function signedOf(receipt: ExitReceipt) {
  return receipt.明细
    .filter((line) => line.签收状态 === '已签收')
    .map((line) => line.工作项编号)
}

function addedLater(receipt: ExitReceipt) {
  return (receipt.工作项编号 ?? []).filter((no) => !receipt.首次接收工作项.includes(no))
}

function pendingRoster(shift: ExitShift) {
  const verified = new Set(
    (snapshot.value?.工作项 ?? [])
      .filter((item) => item.班次编号 === shift.班次编号 && item.核验状态 === '已核实')
      .map((item) => item.原班人员),
  )
  return shift.原班名单.filter((person) => !verified.has(person))
}

async function run(task: () => Promise<{ message: string }>) {
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await task()
    notice.value = result.message
    await loadSelected()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function loadSelected() {
  try {
    const result = await loadContract(selected.value)
    snapshot.value = result.data
    if (!snapshot.value.班次.some((shift) => shift.id === receiptShift.value)) {
      receiptShift.value = snapshot.value.班次[0]?.id ?? 0
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '合同读取失败'
  }
}

onMounted(async () => {
  try {
    contracts.value = (await listContracts()).data
  } catch {
    contracts.value = []
  }
  await loadSelected()
})

const onInitiate = () => run(() => initiateExit(selected.value, '分包经理'))
const onSubmitReceipt = () =>
  run(() => submitReceipt(selected.value, receiptShift.value, receiver.value, null))
const onClaim = (receiptNo: string) => run(() => claimReceipt(receiptNo))
const onSign = (receiptNo: string, itemNo: string) => run(() => signItem(receiptNo, itemNo))
const onAdvance = (shiftId: number) => run(() => advanceShift(shiftId))
const onBackfill = (shiftId: number, person: string) =>
  run(() => backfillWork(selected.value, shiftId, person, `${person} 的当班工作（接班人核对后补记）`))
const onClose = () => run(() => closeContract(selected.value))
const onReopen = () =>
  run(async () => {
    const result = await reopenHandover(selected.value)
    trace.value = JSON.stringify(result.data, null, 2)
    return result
  })
</script>

<style scoped>
.exit-page h3 { margin: 20px 0 8px; font-size: 15px; }
.blocker { color: #b42318; font-size: 13px; }
.notice-text { color: #175849; font-size: 13px; }
.hint { color: var(--muted); font-size: 12px; }
.ledger { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-bottom: 12px; }
.ledger select, .exit-page .page-actions select {
  border: 1px solid var(--border); border-radius: 6px; padding: 6px 10px; font-size: 13px;
}
.receipt-card {
  border: 1px solid var(--border); border-radius: 8px; background: #fff;
  padding: 10px 12px; margin-bottom: 10px; display: grid; gap: 6px;
}
.receipt-card header { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 13px; }
.receipt-card .tag { background: #e8f1ec; border-radius: 999px; padding: 2px 8px; font-size: 12px; }
.ledger-actions { margin-top: 14px; }
.trace {
  background: #1e293b; color: #e2e8f0; padding: 12px; border-radius: 8px;
  font-size: 12px; max-height: 320px; overflow: auto; white-space: pre-wrap;
}
</style>
