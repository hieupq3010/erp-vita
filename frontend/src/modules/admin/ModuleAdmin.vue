<script setup lang="ts">
import { ref } from 'vue'
import { CORE_MODULE_IDS } from '../../core/access'
import { callMethod } from '../../core/api'
import { describeError } from '../../core/apiError'
import { loadSession, session } from '../../core/session'
import ParityModulesSettingsPanel from '../settings/ParityModulesSettingsPanel.vue'

const error = ref<string | null>(null)

/** Gọi `frappe_api.set_module`: server kiểm quyền System Manager, phụ thuộc cứng và khoá mod_core. */
async function toggle(id: string, enabled: boolean): Promise<void> {
  error.value = null
  try {
    await callMethod('vita_erp.vita_core.frappe_api.set_module', { module: id, enabled: enabled ? 1 : 0 })
  } catch (e) {
    error.value = describeError(e, 'Không đổi được trạng thái module.')
  }
  await loadSession()
}
</script>

<template>
  <section class="card" data-testid="module-admin">
    <h1>Bật/Tắt module</h1>
    <p>Tắt module không xoá dữ liệu: API trả 403 và menu bị ẩn.</p>
    <p v-if="error" class="state error" role="alert" data-testid="module-admin-error">{{ error }}</p>
    <table>
      <thead>
        <tr><th>Module</th><th>Trạng thái</th><th /></tr>
      </thead>
      <tbody>
        <tr v-for="id in CORE_MODULE_IDS" :key="id">
          <td><code>{{ id }}</code></td>
          <td>
            <span class="badge" :class="{ on: session.data?.modules[id] }">
              {{ session.data?.modules[id] ? 'Bật' : 'Tắt' }}
            </span>
          </td>
          <td>
            <button
              class="switch"
              role="switch"
              :aria-checked="session.data?.modules[id] === true"
              :aria-label="`Bật/tắt ${id}`"
              :disabled="id === 'mod_core'"
              :data-testid="`toggle-${id}`"
              @click="toggle(id, !(session.data?.modules[id] === true))"
            >
              {{ session.data?.modules[id] ? 'ON' : 'OFF' }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <ParityModulesSettingsPanel />
  </section>
</template>
