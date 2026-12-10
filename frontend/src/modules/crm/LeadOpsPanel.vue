<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { can } from '../../core/access'
import { describeError } from '../../core/apiError'
import { session } from '../../core/session'
import { toastError, toastOk } from '../../design-system/toast'
import { autoAssignLead, CHANNELS, listLeadOutcomes, listOnDuty, logLeadOutcome, myDuty, reassignLead, RESULTS, setDuty, setLeadTags, type DutyUser, type LeadOutcome } from './opsApi'

const props = defineProps<{ name: string; tags: string; owner: string; escalation: number; open: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const tagList = ref<string[]>(props.tags.split(',').map((t) => t.trim()).filter((t) => t !== ''))
const tagInput = ref('')
const outcomes = ref<LeadOutcome[]>([])
const duty = ref(false)
const onDuty = ref<DutyUser[]>([])
const form = ref({ channel: 'CALL', result: 'NO_ANSWER', note: '', next: '' })
const target = ref('')
const busy = ref(false)
const canWrite = computed(() => session.data !== null && can(session.data, 'mod_crm', 'write'))
const isManager = computed(() => session.data !== null && can(session.data, 'mod_crm', 'approve'))

async function load(): Promise<void> {
  try {
    outcomes.value = await listLeadOutcomes(props.name)
    duty.value = (await myDuty()).on_duty
    onDuty.value = await listOnDuty()
  } catch (e) {
    toastError(describeError(e, 'Không tải được lịch sử liên hệ.'))
  }
}
async function run(fn: () => Promise<unknown>, ok: string, fail: string, reload = false): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    await load()
    if (reload) emit('changed')
  } catch (e) {
    toastError(describeError(e, fail))
  } finally {
    busy.value = false
  }
}
async function addTag(): Promise<void> {
  const t = tagInput.value.trim()
  if (t === '') return
  const next = [...tagList.value, t]
  await run(async () => { tagList.value = (await setLeadTags(props.name, next)).tags }, 'Đã lưu nhãn', 'Không lưu được nhãn.')
  tagInput.value = ''
}
const dropTag = (t: string): Promise<void> => run(async () => { tagList.value = (await setLeadTags(props.name, tagList.value.filter((x) => x !== t))).tags }, 'Đã bỏ nhãn', 'Không bỏ được nhãn.')
async function log(): Promise<void> {
  await run(() => logLeadOutcome(props.name, form.value.channel, form.value.result, form.value.note, form.value.next), 'Đã ghi kết quả liên hệ', 'Không ghi được kết quả.', true)
  form.value = { ...form.value, note: '', next: '' }
}
const toggleDuty = (): Promise<void> => run(async () => { duty.value = (await setDuty(!duty.value)).on_duty }, duty.value ? 'Đã tắt nhận lead mới' : 'Đã bật nhận lead mới', 'Không đổi được trạng thái trực.')
const auto = (): Promise<void> => run(() => autoAssignLead(props.name), 'Đã giao lead cho người đang trực ít việc nhất', 'Không giao tự động được.', true)
const reassign = (): Promise<void> => run(() => reassignLead(props.name, target.value.trim()), 'Đã chuyển lead', 'Không chuyển được lead.', true)
onMounted(() => void load())
</script>

<template>
  <section class="lops" data-testid="lead-ops">
    <h3 class="blabel">Nhãn</h3>
    <div class="lops-row" data-testid="lead-tags">
      <span v-for="t in tagList" :key="t" class="bchip">{{ t }}<button v-if="canWrite" type="button" class="lops-x" :aria-label="`Bỏ nhãn ${t}`" @click="dropTag(t)">×</button></span>
      <span v-if="tagList.length === 0" class="hint">Chưa có nhãn.</span>
      <template v-if="canWrite">
        <input v-model="tagInput" aria-label="Nhãn mới" maxlength="30" @keydown.enter.prevent="addTag" />
        <button type="button" class="bbtn" :disabled="busy || tagInput.trim() === ''" @click="addTag">Thêm nhãn</button>
      </template>
    </div>

    <h3 class="blabel">Người phụ trách</h3>
    <p>{{ owner || 'Chưa giao' }}<template v-if="escalation > 0"> · đã nhắc/chuyển {{ escalation }} lần do chưa phản hồi</template></p>
    <div v-if="canWrite" class="lops-row">
      <button type="button" class="bbtn" data-testid="duty-toggle" :aria-pressed="duty" :disabled="busy" @click="toggleDuty">{{ duty ? 'Đang trực: bấm để tắt' : 'Bật “đang trực, nhận lead mới”' }}</button>
      <template v-if="isManager && open">
        <button type="button" class="bbtn" data-testid="lead-auto" :disabled="busy || onDuty.length === 0" @click="auto">Giao tự động</button>
        <input v-model="target" aria-label="Chuyển cho (tài khoản)" placeholder="Chuyển cho tài khoản…" />
        <button type="button" class="bbtn" :disabled="busy || target.trim() === ''" @click="reassign">Chuyển lead</button>
      </template>
    </div>
    <p class="hint">Đang trực: {{ onDuty.length === 0 ? 'chưa ai' : onDuty.map((d) => `${d.user} (${d.open_leads} lead mở)`).join(', ') }}</p>

    <h3 class="blabel">Kết quả liên hệ</h3>
    <form v-if="canWrite && open" class="bform" data-testid="outcome-form" @submit.prevent="log">
      <div class="bfield"><label for="lo-c">Kênh</label><select id="lo-c" v-model="form.channel"><option v-for="(l, k) in CHANNELS" :key="k" :value="k">{{ l }}</option></select></div>
      <div class="bfield"><label for="lo-r">Kết quả</label><select id="lo-r" v-model="form.result"><option v-for="(l, k) in RESULTS" :key="k" :value="k">{{ l }}</option></select></div>
      <div v-if="form.result === 'CALL_BACK'" class="bfield"><label for="lo-n">Ngày hẹn</label><input id="lo-n" v-model="form.next" type="date" required /></div>
      <div class="bfield full"><label for="lo-t">Ghi chú</label><input id="lo-t" v-model="form.note" maxlength="300" /></div>
      <div class="bfield full"><div><button type="submit" class="bbtn primary" :disabled="busy">Ghi kết quả</button></div></div>
    </form>
    <ul class="lops-list" data-testid="outcome-list">
      <li v-for="o in outcomes" :key="o.name"><strong>{{ RESULTS[o.result] ?? o.result }}</strong> · {{ CHANNELS[o.channel] ?? o.channel }} · {{ o.logged_by }} · {{ o.creation.slice(0, 16) }}<template v-if="o.next_action_date"> · hẹn {{ o.next_action_date }}</template><template v-if="o.note"> · {{ o.note }}</template></li>
      <li v-if="outcomes.length === 0" class="hint">Chưa ghi lần liên hệ nào.</li>
    </ul>
  </section>
</template>

<style scoped>
.lops { display: grid; gap: var(--space-12); margin-top: var(--space-16); }
.lops-row { display: flex; flex-wrap: wrap; gap: var(--space-8); align-items: center; }
.lops-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--space-8); }
.lops-x { border: 0; background: none; cursor: pointer; margin-left: var(--space-4); color: inherit; }
.lops-row input { flex: 1 1 160px; min-width: 0; }
</style>
