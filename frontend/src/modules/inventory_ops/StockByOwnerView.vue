<script setup lang="ts">
import { computed, ref } from 'vue'
import ForbiddenView from '../../core/ForbiddenView.vue'
import { fold, formatDate } from '../../core/format'
import { useAsync } from '../../core/useAsync'
import BaseFilterBar from '../../design-system/BaseFilterBar.vue'
import BasePageHeader from '../../design-system/BasePageHeader.vue'
import BaseStatusPill from '../../design-system/BaseStatusPill.vue'
import { stockByOwner } from './wmsApi'
import { expiryTone, qtyText } from './wmsLogic'

const load = useAsync(() => stockByOwner(''), 'Không tải được tồn theo chủ hàng.')
const q = ref('')
const groups = computed(() => {
  const n = fold(q.value.trim())
  return (load.data.value ?? [])
    .map((g) => ({ ...g, items: g.items.filter((i) => n === '' || fold(`${g.owner} ${i.item}`).includes(n)) }))
    .filter((g) => g.items.length > 0)
})
</script>

<template>
  <ForbiddenView v-if="load.forbidden.value" :code="load.forbidden.value" />
  <div v-else class="bpage" data-testid="stock-by-owner">
    <BasePageHeader eyebrow="Kho" title="Hàng tồn theo chủ hàng" subtitle="Lô và hạn dùng: đỏ dưới 6 tháng, vàng dưới 9 tháng" />
    <p v-if="load.error.value" class="bnote error" role="alert">{{ load.error.value }} <button type="button" class="bbtn" @click="load.reload">Thử lại</button></p>
    <BaseFilterBar v-model:search="q" placeholder="Tìm chủ hàng, mặt hàng…" />
    <p v-if="load.loading.value" class="bnote" aria-busy="true">Đang tải…</p>
    <p v-else-if="groups.length === 0" class="bnote">Không có hàng tồn phù hợp.</p>
    <section v-for="g in groups" :key="g.owner" class="grp">
      <h2>{{ g.owner }} <span class="meta">tổng {{ qtyText(g.qty) }}</span></h2>
      <div v-for="i in g.items" :key="i.item" class="btable-wrap">
        <table class="btable">
          <caption class="cap">{{ i.item }} · tồn {{ qtyText(i.qty) }}</caption>
          <thead><tr><th scope="col">Lô</th><th scope="col">Kho</th><th scope="col" class="num">Tồn</th><th scope="col">Hạn dùng</th><th scope="col">Mức</th></tr></thead>
          <tbody>
            <tr v-for="l in i.lots" :key="`${l.warehouse}|${l.lot}`">
              <td>{{ l.lot || '—' }}</td><td>{{ l.warehouse }}</td><td class="num">{{ qtyText(l.qty) }}</td>
              <td>{{ l.expiry ? formatDate(l.expiry) : '—' }}</td>
              <td><BaseStatusPill :label="expiryTone(l.band).label" :tone="expiryTone(l.band).tone" /></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.grp { margin-top: var(--space-16); }
.grp h2 { font-size: var(--font-size-16); margin: 0 0 var(--space-8); }
.meta { color: var(--color-text-muted); font-size: var(--font-size-13); font-weight: normal; }
.cap { text-align: left; font-weight: var(--font-weight-medium); padding: var(--space-8) var(--space-10); }
.btable-wrap { max-height: none; margin-bottom: var(--space-8); }
</style>
