import { callMethod, callRead } from '../../core/api'
import { methodPath } from '../../core/docConfig'
import type { PackageDetail, PackageFields, RelatedPackage, TaskRowIn, TaskTemplate } from './packageTypes'

const p = (fn: string): string => methodPath('mod_tender_kanban', `package.${fn}`)
const js = (v: unknown): string => JSON.stringify(v)

export const createPackage = (fields: PackageFields): Promise<{ name: string; status: string }> => callMethod(p('create_package'), { fields: js(fields) })
export const loadPackage = (name: string): Promise<PackageDetail> => callRead<PackageDetail>(p('package_detail'), { name })
export const setPeople = (name: string, phu_trach: string, handler: string, watchers: readonly string[]): Promise<{ watchers: string[] }> =>
  callMethod(p('set_people'), { name, phu_trach, handler, watchers: js(watchers) })
export const loadTemplates = (name: string): Promise<TaskTemplate[]> => callRead<TaskTemplate[]>(p('task_templates'), { name })
export const createTasks = (name: string, rows: readonly TaskRowIn[]): Promise<{ created: { name: string; work_item: string }[] }> =>
  callMethod(p('create_tasks'), { name, rows: js(rows) })
export const packagesForCustomer = (customer: string): Promise<RelatedPackage[]> => callRead<RelatedPackage[]>(p('packages_for_customer'), { customer })
