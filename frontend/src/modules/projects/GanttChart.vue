<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import { ITEM_STATUS_LABEL, type Gantt } from './portfolio'

const props = defineProps<{ gantt: Gantt }>()
const scroller = ref<HTMLElement | null>(null)

/** Cuộn tới vạch "hôm nay" khi mở tab. */
onMounted(async () => {
  await nextTick()
  const el = scroller.value
  const pct = Number(props.gantt.today_pct)
  if (el && Number.isFinite(pct)) el.scrollLeft = Math.max(0, (el.scrollWidth * pct) / 100 - el.clientWidth / 2)
})
</script>

<template>
  <div v-if="gantt.bars.length === 0" class="bempty"><strong>Chưa có việc nào có ngày</strong>Thêm ngày bắt đầu hoặc hạn cho việc để hiện Gantt.</div>
  <div v-else class="gt" data-testid="gantt">
    <div ref="scroller" class="gt-scroll" tabindex="0" role="region" aria-label="Biểu đồ Gantt, cuộn ngang để xem hết thời gian">
      <div class="gt-axis" :style="{ '--gt-days': gantt.days }">
        <span>{{ gantt.from }}</span><span>{{ gantt.to }}</span>
      </div>
      <ul class="gt-rows">
        <li v-for="b in gantt.bars" :key="b.name" class="gt-row">
          <span class="gt-label" :style="{ paddingLeft: `calc(var(--space-12) * ${b.depth})` }"><b>{{ b.code }}</b> {{ b.title }}</span>
          <span class="gt-track" :style="{ '--gt-days': gantt.days }">
            <i v-if="gantt.today_pct !== null" class="gt-today" :style="{ left: `${gantt.today_pct}%` }" aria-hidden="true" />
            <i
              class="gt-bar"
              :class="{ ms: b.is_milestone, late: b.late, done: b.status === 'Completed' }"
              :style="{ left: `${b.left_pct}%`, width: `${b.width_pct}%` }"
              :title="`${b.title}: ${ITEM_STATUS_LABEL[b.status] ?? b.status}, ${b.progress}%`"
            ><u :style="{ width: `${b.progress}%` }" /></i>
          </span>
        </li>
      </ul>
    </div>
    <!-- Màn nhỏ: danh sách mốc thay cho biểu đồ ngang -->
    <ul class="gt-list">
      <li v-for="b in gantt.bars" :key="`l-${b.name}`">
        <strong>{{ b.code }} {{ b.title }}</strong>
        <span>{{ ITEM_STATUS_LABEL[b.status] ?? b.status }} · {{ b.progress }}%<template v-if="b.late"> · Trễ hạn</template></span>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.gt-scroll { overflow-x: auto; border: 1px solid var(--color-border-subtle); border-radius: var(--radius-card); }
.gt-axis, .gt-rows { min-width: 880px; }
.gt-axis { display: flex; justify-content: space-between; padding: var(--space-8) var(--space-12) var(--space-8) calc(220px + var(--space-12)); font-size: var(--font-size-12); color: var(--color-text-subtle); border-bottom: 1px solid var(--color-border-subtle); }
.gt-rows { list-style: none; margin: 0; padding: 0; }
.gt-row { display: grid; grid-template-columns: 220px minmax(0, 1fr); align-items: center; border-bottom: 1px solid var(--color-border-subtle); min-height: 36px; }
.gt-label { padding: var(--space-6) var(--space-12); font-size: var(--font-size-13); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; position: sticky; left: 0; background: var(--color-surface-page); z-index: 1; }
.gt-label b { color: var(--color-text-subtle); font-weight: var(--font-weight-medium); margin-right: var(--space-4); }
.gt-track { position: relative; height: 36px; margin-right: var(--space-12); }
.gt-bar { position: absolute; top: 10px; height: 16px; border-radius: var(--radius-card); background: var(--color-brand-primary-tint10); border: 1px solid var(--color-brand-primary-strong); overflow: hidden; min-width: 6px; }
.gt-bar u { display: block; height: 100%; background: var(--color-brand-primary-strong); opacity: 0.55; }
.gt-bar.ms { top: 8px; height: 20px; background: var(--color-text-strong); border-color: var(--color-text-strong); }
.gt-bar.ms u { background: var(--color-brand-primary-strong); opacity: 1; }
.gt-bar.late { border-color: var(--color-semantic-danger-text); background: var(--v-danger-bg); }
.gt-bar.done { border-color: var(--color-semantic-success-text); }
.gt-today { position: absolute; top: 0; bottom: 0; width: 0; border-left: 2px dashed var(--color-semantic-danger-text); z-index: 1; }
.gt-list { display: none; list-style: none; margin: 0; padding: 0; }
@media (max-width: 768px) {
  .gt-scroll { display: none; }
  .gt-list { display: block; }
  .gt-list li { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-10) 0; border-bottom: 1px solid var(--color-border-subtle); font-size: var(--font-size-13); }
  .gt-list span { color: var(--color-text-subtle); }
}
</style>
