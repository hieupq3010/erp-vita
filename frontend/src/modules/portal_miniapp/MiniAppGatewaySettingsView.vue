<script setup lang="ts">
import { WHITELIST } from './logic'
</script>

<template>
  <section aria-labelledby="gw-title" data-testid="miniapp-gateway">
    <div class="page-head"><h1 id="gw-title">Cổng Mini App</h1></div>
    <p class="state">
      Token cổng khách hàng được ký riêng, có hạn và có phạm vi. Mặc định từ chối; token này không dùng được cho API nội bộ.
    </p>
    <table class="panel">
      <caption>Danh sách được phép (whitelist)</caption>
      <thead>
        <tr><th scope="col">Phạm vi</th><th scope="col">DocType</th><th scope="col">Hành động</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in WHITELIST" :key="`${r.scope}-${r.doctype}`">
          <td>{{ r.scope }}</td>
          <td>{{ r.doctype }}</td>
          <td>{{ r.actions.join(', ') }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>
