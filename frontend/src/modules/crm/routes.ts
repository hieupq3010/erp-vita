import type { RouteRecordRaw } from 'vue-router'

const r = (path: string, title: string, component: NonNullable<RouteRecordRaw['component']>, requires = 'read'): RouteRecordRaw => ({
  path,
  component,
  meta: { module: 'mod_crm', requires, title },
})

export const crmRoutes: RouteRecordRaw[] = [
  r('/vita/crm', 'CRM: Deal', () => import('./PipelineView.vue')),
  r('/vita/crm/deals/:name', 'Chi tiết deal', () => import('./DealDetailView.vue')),
  r('/vita/crm/leads', 'Lead', () => import('./LeadListView.vue')),
  r('/vita/crm/leads/:name', 'Chi tiết lead', () => import('./LeadDetailView.vue')),
  r('/vita/crm/funnel', 'Phễu bán hàng', () => import('./FunnelView.vue')),
  r('/vita/crm/customers', 'Khách hàng', () => import('./CustomerListView.vue')),
  r('/vita/crm/customers/:name', 'Chi tiết khách hàng', () => import('./CustomerDetailView.vue')),
  r('/vita/crm/contacts', 'Liên hệ', () => import('./ContactListView.vue')),
  r('/vita/crm/import', 'Nhập lead', () => import('./ImportView.vue'), 'create'),
  r('/vita/crm/tickets', 'Phiếu kỹ thuật', () => import('./ServiceTicketsView.vue')),
  r('/vita/crm/trash', 'Thùng rác CRM', () => import('./TrashView.vue'), 'delete'),
  r('/vita/crm/customer360', 'Hồ sơ khách hàng 360', () => import('./Customer360View.vue')),
]
