import { createApp } from 'vue'
import App from './App.vue'
import './design-system/tokens.css'
import './design-system/animations.css'
import './design-system/vita.css'
import './design-system/components.css'
import './design-system/shell.css'
import './design-system/ui.css'
import { listenPushMessages, syncPushSubscription } from './core/pushClient'
import { loadSession } from './core/session'
import { router } from './router'

// Không dùng top-level await: target build cũ (es2020) không hỗ trợ.
void loadSession().then(() => {
  createApp(App).use(router).mount('#app')
  listenPushMessages((path) => void router.push(path))
  void syncPushSubscription()
})
