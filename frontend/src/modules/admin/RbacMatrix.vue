<script setup lang="ts">
const ACTIONS = ['read', 'create', 'write', 'delete', 'submit', 'cancel', 'approve', 'export', 'print', 'view_cost_margin', 'override_price', 'lock_unlock']
const SCOPES = ['OWN_ONLY', 'DEPARTMENT', 'APPROVER_QUEUE', 'BRANCH_WAREHOUSE', 'COMPANY_ALL']
</script>

<template>
  <section class="card" data-testid="rbac-matrix">
    <h1>Phân quyền theo vị trí</h1>
    <p>Ma trận Vị trí × Module × Hành động × Phạm vi dữ liệu. Nguồn chân lý nằm ở server.</p>
    <h2>Hành động</h2>
    <p><span v-for="a in ACTIONS" :key="a" class="badge">{{ a }}</span></p>
    <h2>Phạm vi dữ liệu</h2>
    <p><span v-for="s in SCOPES" :key="s" class="badge">{{ s }}</span></p>
  </section>
</template>
