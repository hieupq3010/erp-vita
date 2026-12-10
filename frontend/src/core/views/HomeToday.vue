<script setup lang="ts">
import { computed, ref } from 'vue'
import { formatVnd } from '../money'
import type { HomeAction, HomeBlock } from '../shellApi'
import BaseIcon from '../../design-system/BaseIcon.vue'
import { isIconName, type IconName } from '../../design-system/iconRegistry'

const props = defineProps<{ blocks: readonly HomeBlock[]; actions: readonly HomeAction[] }>()

const showEmpty = ref(false)
const active = computed(() => props.blocks.filter((b) => b.count > 0))
const quiet = computed(() => props.blocks.filter((b) => b.count === 0))
const shown = computed(() => (showEmpty.value ? props.blocks : active.value))

const iconOf = (name: string | undefined, fallback: IconName): IconName => (name !== undefined && isIconName(name) ? name : fallback)
const MONEY = new Set(['deals_hot', 'sales_pending', 'purchase_pending', 'retail_debt', 'handover_pending', 'voucher_pending', 'payout_pending', 'retail_orders_open', 'retail_orders_shipping'])
</script>

<template>
  <section class="ht" aria-labelledby="today-title" data-testid="home-today">
    <div class="ht-head">
      <h2 id="today-title">Hôm nay</h2>
      <nav v-if="actions.length > 0" class="ht-actions" aria-label="Thao tác chính" data-testid="home-actions">
        <router-link v-for="(a, i) in actions" :key="a.id" :to="a.route" class="bbtn" :class="i === 0 ? 'primary' : 'ghost'" :data-action="a.id">
          <BaseIcon :name="iconOf(a.icon, 'create')" :size="16" />{{ a.label }}
        </router-link>
      </nav>
    </div>

    <p v-if="blocks.length === 0" class="hint" data-testid="home-today-none">Vị trí của bạn chưa được cấp quyền xem khối nghiệp vụ nào.</p>
    <p v-else-if="active.length === 0" class="hint" data-testid="home-today-clear">Hôm nay không có việc nào cần chú ý trong {{ blocks.length }} khối bạn theo dõi.</p>

    <ul class="ht-grid" data-testid="home-today-blocks">
      <li v-for="b in shown" :key="b.id" class="ht-card" :class="{ quiet: b.count === 0 }" :data-block="b.id">
        <router-link :to="b.route" class="ht-top">
          <span class="ht-ico" :class="{ hot: (b.alert ?? 0) > 0 }"><BaseIcon :name="iconOf(b.icon, 'tasks')" :size="18" /></span>
          <span class="ht-name">{{ b.title }}</span>
          <span class="ht-count" :data-testid="`block-count-${b.id}`">{{ b.count }}</span>
        </router-link>
        <p v-if="(b.alert ?? 0) > 0 || (b.amount && MONEY.has(b.id) && b.count > 0)" class="ht-meta">
          <span v-if="(b.alert ?? 0) > 0" class="ht-late">{{ b.alert }} cần xử lý gấp</span>
          <span v-if="b.amount && MONEY.has(b.id) && b.count > 0" class="ht-sum">{{ formatVnd(b.amount) }}</span>
        </p>
        <ul v-if="b.items.length > 0" class="ht-items">
          <li v-for="it in b.items.slice(0, 3)" :key="it.route + it.label">
            <router-link :to="it.route"><strong>{{ it.label }}</strong><small v-if="it.sub">{{ it.sub }}</small></router-link>
          </li>
        </ul>
      </li>
    </ul>

    <button v-if="quiet.length > 0 && active.length > 0" type="button" class="ht-toggle" :aria-expanded="showEmpty" data-testid="home-today-toggle" @click="showEmpty = !showEmpty">
      {{ showEmpty ? 'Ẩn các khối trống' : `Hiện ${quiet.length} khối trống` }}
    </button>
  </section>
</template>

<style scoped>
.ht { display: flex; flex-direction: column; gap: var(--space-12); }
.ht-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-12); flex-wrap: wrap; }
.ht-head h2 { margin: 0; font-size: var(--font-size-16); font-weight: var(--font-weight-medium); color: var(--color-text-strong); }
.ht-actions { display: flex; flex-wrap: wrap; gap: var(--space-8); }
.ht-grid { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: var(--space-12); }
.ht-card { display: flex; flex-direction: column; gap: var(--space-8); min-width: 0; padding: var(--space-12) var(--space-16); border: 1px solid var(--v-line); border-radius: 12px; background: var(--v-bg-page); }
.ht-card.quiet { background: transparent; border-style: dashed; }
.ht-top { display: flex; align-items: center; gap: var(--space-10); color: var(--color-text-strong); text-decoration: none; border-radius: 8px; }
.ht-top:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
.ht-ico { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: 8px; background: var(--color-brand-primary-tint10); color: var(--color-brand-primary-strong); }
.ht-ico.hot { background: var(--color-semantic-danger-soft); color: var(--color-semantic-danger-text); }
.ht-name { flex: 1; min-width: 0; font-size: var(--font-size-13); font-weight: var(--font-weight-medium); overflow-wrap: anywhere; }
.ht-count { font-size: var(--font-size-20); font-weight: var(--font-weight-medium); font-variant-numeric: tabular-nums; }
.ht-meta { display: flex; justify-content: space-between; gap: var(--space-8); margin: 0; font-size: var(--font-size-12); }
.ht-late { color: var(--color-semantic-danger-text); }
.ht-sum { margin-left: auto; color: var(--color-text-muted); font-variant-numeric: tabular-nums; }
.ht-items { list-style: none; margin: 0; padding: var(--space-8) 0 0; border-top: 1px solid var(--color-border-subtle); display: flex; flex-direction: column; gap: var(--space-2); }
.ht-items a { display: flex; flex-direction: column; padding: var(--space-4) var(--space-6); border-radius: 6px; color: var(--color-text-secondary); text-decoration: none; }
.ht-items a:hover { background: var(--color-surface-hover); }
.ht-items a:focus-visible { outline: 2px solid var(--v-focus); outline-offset: -2px; }
.ht-items strong { font-size: var(--font-size-13); font-weight: var(--font-weight-medium); color: var(--color-text-strong); overflow-wrap: anywhere; }
.ht-items small { font-size: var(--font-size-12); color: var(--color-text-muted); }
.ht-toggle { align-self: flex-start; min-height: 32px; padding: 0 var(--space-12); border: 1px solid var(--color-border-medium); border-radius: var(--radius-tag); background: var(--v-bg-page); color: var(--color-text-secondary); font: inherit; font-size: var(--font-size-13); cursor: pointer; }
.ht-toggle:hover { background: var(--color-surface-hover); }
.ht-toggle:focus-visible { outline: 2px solid var(--v-focus); outline-offset: 2px; }
@media (max-width: 480px) {
  .ht-grid { grid-template-columns: minmax(0, 1fr); }
  .ht-actions { width: 100%; }
  .ht-actions .bbtn { flex: 1 1 auto; min-height: 44px; justify-content: center; }
  .ht-toggle { min-height: 44px; }
}
</style>
