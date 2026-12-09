<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { describeError, isForbidden } from '../../core/apiError'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { formatDate } from '../../core/format'
import { loadSession } from '../../core/session'
import BaseAvatar from '../../design-system/BaseAvatar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { toastError, toastOk } from '../../design-system/toast'
import { assignPosition, fetchDesignations, fetchMyProfile, fetchProfile, positionSummary, profileError, saveProfile, switchPosition, type Profile } from './profile'

const route = useRoute()
const target = computed(() => (typeof route.params.id === 'string' ? route.params.id : ''))
const profile = ref<Profile | null>(null)
const designations = ref<string[]>([])
const loading = ref(true)
const forbidden = ref<string | null>(null)
const error = ref<string | null>(null)
const busy = ref(false)
const editing = ref(false)
const extra = ref('')
const form = reactive({ employee_name: '', designation: '', cell_number: '' })
const formError = computed(() => (editing.value ? profileError(form) : null))
const extras = computed(() => profile.value?.positions.filter((o) => !o.primary) ?? [])
const canSwitch = computed(() => profile.value?.is_self === true && (profile.value.positions.length ?? 0) > 0)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    profile.value = target.value === '' ? await fetchMyProfile() : await fetchProfile(target.value)
  } catch (e) {
    if (isForbidden(e)) forbidden.value = 'ERR_PERMISSION_DENIED'
    else error.value = describeError(e, 'Không tải được hồ sơ.')
  } finally {
    loading.value = false
  }
}
onMounted(() => {
  void load()
  void fetchDesignations().then((d) => (designations.value = d)).catch(() => (designations.value = []))
})
watch(target, () => {
  editing.value = false
  void load()
})

function startEdit(): void {
  const p = profile.value
  if (p === null) return
  Object.assign(form, { employee_name: p.name, designation: p.designation, cell_number: p.phone })
  editing.value = true
}
async function run(fn: () => Promise<unknown>, ok: string, refreshSession = false): Promise<void> {
  busy.value = true
  try {
    await fn()
    toastOk(ok)
    editing.value = false
    if (refreshSession) await loadSession() // quyền hiệu lực đổi theo vị trí đang dùng
    await load()
  } catch (e) {
    toastError(describeError(e, 'Thao tác chưa thành công.'))
  } finally {
    busy.value = false
  }
}
const save = (): Promise<void> | void => {
  const err = profileError(form)
  if (err !== null) return void toastError(err)
  return run(() => saveProfile(profile.value?.id ?? '', form), 'Đã lưu hồ sơ.')
}
const pick = (designation: string): Promise<void> => run(() => switchPosition(designation), designation === '' ? 'Đang dùng hợp quyền của mọi vị trí.' : `Đã chuyển sang vị trí ${designation}.`, true)
const addPosition = (): Promise<void> | void => {
  if (extra.value.trim() === '') return void toastError('Chọn chức danh cần bổ nhiệm thêm.')
  const d = extra.value.trim()
  extra.value = ''
  return run(() => assignPosition(profile.value?.id ?? '', d), `Đã bổ nhiệm thêm ${d}.`)
}
const dropPosition = (d: string): Promise<void> => run(() => assignPosition(profile.value?.id ?? '', d, true), `Đã gỡ vị trí ${d}.`)
const STEP_CLASS = ['Cấp 1', 'Cấp 2', 'Cấp 3']
</script>

<template>
  <ForbiddenView v-if="forbidden" :code="forbidden" />
  <div v-else class="bpage" data-testid="employee-profile">
    <BasePageHeader eyebrow="Nhân sự" :title="profile ? profile.name : 'Hồ sơ nhân viên'" :subtitle="profile ? `${profile.designation || 'Chưa có chức danh'} · ${profile.department || 'Chưa có phòng ban'}` : ''">
      <template #actions>
        <button v-if="profile?.can_edit && !editing" type="button" class="bbtn primary" @click="startEdit">Sửa hồ sơ</button>
        <router-link class="bbtn" to="/vita/hrm/directory">Danh bạ</router-link>
      </template>
    </BasePageHeader>

    <p v-if="error" class="bnote error" role="alert">{{ error }} <button type="button" class="bbtn" @click="load">Thử lại</button></p>
    <div v-else-if="loading && profile === null" aria-busy="true"><span v-for="n in 4" :key="n" class="bskel" style="height: 40px; margin-bottom: 8px" /></div>

    <template v-else-if="profile">
      <div class="pf-head"><BaseAvatar :name="profile.name" :size="56" /><div><strong>{{ profile.name }}</strong><div class="sub">{{ profile.id }}</div></div><BaseStatusPill :status="profile.status" /></div>

      <div class="pf-grid">
        <section aria-labelledby="pf-info">
          <h2 id="pf-info">Thông tin</h2>
          <dl v-if="!editing" class="pf-dl">
            <div><dt>Chức danh</dt><dd>{{ profile.designation || '—' }}</dd></div>
            <div><dt>Phòng ban</dt><dd>{{ profile.department || '—' }}</dd></div>
            <div><dt>Chi nhánh</dt><dd>{{ profile.branch || '—' }}</dd></div>
            <div><dt>Email</dt><dd>{{ profile.email || '—' }}</dd></div>
            <div><dt>Điện thoại</dt><dd>{{ profile.phone || '—' }}</dd></div>
            <div><dt>Vào làm</dt><dd>{{ formatDate(profile.joined) }}</dd></div>
            <div>
              <dt>Quản lý trực tiếp</dt>
              <dd v-if="profile.manager"><router-link :to="`/vita/hrm/profile/${profile.manager.id}`">{{ profile.manager.name }}</router-link> · {{ profile.manager.designation }}</dd>
              <dd v-else>Chưa có</dd>
            </div>
          </dl>
          <form v-else class="bform" novalidate @submit.prevent="save">
            <div class="bfield full"><label for="pf-n">Họ và tên</label><input id="pf-n" v-model="form.employee_name" autocomplete="off" required /></div>
            <div class="bfield">
              <label for="pf-d">Chức danh</label>
              <input id="pf-d" v-model="form.designation" list="pf-desig" autocomplete="off" required />
              <datalist id="pf-desig"><option v-for="d in designations" :key="d" :value="d" /></datalist>
            </div>
            <div class="bfield"><label for="pf-p">Điện thoại</label><input id="pf-p" v-model="form.cell_number" inputmode="tel" autocomplete="off" /></div>
            <p v-if="formError" class="bnote warn full" role="alert">{{ formError }}</p>
            <div class="full"><button type="submit" class="bbtn primary" :disabled="busy">Lưu</button> <button type="button" class="bbtn" @click="editing = false">Hủy</button></div>
          </form>
        </section>

        <section aria-labelledby="pf-chain">
          <h2 id="pf-chain">Chuỗi duyệt đơn nghỉ</h2>
          <p class="sub">Quản lý trực tiếp và chức danh quyết định người duyệt từng cấp.</p>
          <ol class="pf-chain"><li v-for="(c, i) in profile.approval_chain" :key="c.code"><span class="n">{{ i + 1 }}</span><span>{{ c.label }}</span><span class="sub">{{ STEP_CLASS[i] }}</span></li></ol>
        </section>
      </div>

      <section aria-labelledby="pf-pos">
        <h2 id="pf-pos">Vị trí và quyền</h2>
        <p class="sub" data-testid="position-summary">{{ positionSummary(profile.positions) }}. Chuyển vị trí chỉ thu hẹp quyền, không bao giờ mở rộng.</p>
        <fieldset v-if="canSwitch" class="pf-pos">
          <legend class="visually-hidden">Vị trí đang dùng</legend>
          <label class="pf-opt"><input type="radio" name="pos" :checked="!profile.positions.some((o) => o.active)" :disabled="busy" @change="pick('')" /> Tất cả vị trí (hợp quyền)</label>
          <label v-for="o in profile.positions" :key="o.designation" class="pf-opt"><input type="radio" name="pos" :checked="o.active" :disabled="busy" @change="pick(o.designation)" /> {{ o.designation }}<span v-if="o.primary" class="sub"> (chính)</span></label>
        </fieldset>
        <ul v-else class="pf-list"><li v-for="o in profile.positions" :key="o.designation">{{ o.designation }}<span v-if="o.primary" class="sub"> (chính)</span></li></ul>

        <div v-if="profile.can_edit && !profile.is_self" class="pf-assign">
          <h3>Bổ nhiệm thêm vị trí</h3>
          <ul v-if="extras.length > 0" class="pf-list"><li v-for="o in extras" :key="o.designation">{{ o.designation }} <button type="button" class="bbtn ghost" :disabled="busy" @click="dropPosition(o.designation)">Gỡ</button></li></ul>
          <div class="pf-add"><label class="visually-hidden" for="pf-x">Chức danh bổ nhiệm thêm</label><input id="pf-x" v-model="extra" list="pf-desig" autocomplete="off" placeholder="Chức danh" /><button type="button" class="bbtn" :disabled="busy" @click="addPosition">Bổ nhiệm</button></div>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.sub { color: var(--color-text-subtle); font-size: var(--font-size-13); margin: 0; }
h2 { font-size: var(--font-size-15); margin: var(--space-16) 0 var(--space-8); }
h3 { font-size: var(--font-size-13); margin: var(--space-12) 0 var(--space-6); }
.pf-head { display: flex; align-items: center; gap: var(--space-12); margin-bottom: var(--space-8); }
.pf-grid { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--space-24); }
.pf-dl { margin: 0; display: grid; gap: var(--space-6); }
.pf-dl div { display: grid; grid-template-columns: 130px minmax(0, 1fr); gap: var(--space-8); }
.pf-dl dt { color: var(--color-text-subtle); font-size: var(--font-size-13); }
.pf-dl dd { margin: 0; overflow-wrap: anywhere; }
.pf-chain { list-style: none; margin: var(--space-8) 0 0; padding: 0; display: grid; gap: var(--space-6); }
.pf-chain li { display: grid; grid-template-columns: 28px minmax(0, 1fr) auto; align-items: center; gap: var(--space-8); border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); padding: var(--space-6) var(--space-12); }
.pf-chain .n { display: inline-grid; place-items: center; width: 24px; height: 24px; border-radius: 50%; border: 1px solid var(--color-border-medium); font-size: var(--font-size-12); }
.pf-pos { border: 0; margin: var(--space-8) 0 0; padding: 0; display: grid; gap: var(--space-6); }
.pf-opt { display: flex; align-items: center; gap: var(--space-8); }
.pf-list { margin: var(--space-6) 0 0; padding-left: var(--space-16); display: grid; gap: var(--space-4); }
.pf-add { display: flex; gap: var(--space-8); flex-wrap: wrap; margin-top: var(--space-6); }
@media (max-width: 768px) {
  .pf-grid { grid-template-columns: minmax(0, 1fr); }
  .pf-dl div { grid-template-columns: 1fr; gap: 0; }
}
</style>
