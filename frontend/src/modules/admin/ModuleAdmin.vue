<script setup lang="ts">
import { MODULE_IDS } from '../../core/access'
import { isMock, mockSetModule } from '../../core/api'
import { loadSession, session } from '../../core/session'

async function toggle(id: string, enabled: boolean): Promise<void> {
  if (isMock) mockSetModule(id, enabled)
  // Chế độ thật: gọi API ghi cấu hình ở pha sau; server luôn kiểm phụ thuộc cứng + quyền.
  await loadSession()
}
</script>

<template>
  <section class="card" data-testid="module-admin">
    <h1>Bật/Tắt module</h1>
    <p>Tắt module không xoá dữ liệu: API trả 403 và menu bị ẩn.</p>
    <table>
      <thead>
        <tr><th>Module</th><th>Trạng thái</th><th /></tr>
      </thead>
      <tbody>
        <tr v-for="id in MODULE_IDS" :key="id">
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
  </section>
</template>
