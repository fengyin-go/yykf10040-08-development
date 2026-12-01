import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import SubcontractorExitView from '@/views/SubcontractorExitView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/subcontractor-exit', name: 'subcontractor-exit', component: SubcontractorExitView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
