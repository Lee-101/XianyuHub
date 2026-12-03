<script setup lang="ts">
import { computed, ref } from 'vue'
import { Bell } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { useDesktopNotificationsStore } from '@/stores/desktopNotifications'
import { useRealtimeStore } from '@/stores/realtime'
import { desktopNoticeLabels, type DesktopNoticeKind } from '@/utils/desktopNotifications'

const auth = useAuthStore()
const desktop = useDesktopNotificationsStore()
const realtime = useRealtimeStore()
const requesting = ref(false)
const kinds = computed(() => (Object.keys(desktopNoticeLabels) as DesktopNoticeKind[]).filter((kind) =>
  kind === 'buyer_message' ? auth.canSupport : auth.canOperate,
))
const status = computed(() => {
  if (desktop.permission === 'unavailable') return '当前地址或浏览器不支持桌面通知'
  if (desktop.permission === 'denied') return '请在浏览器地址栏的站点权限中允许通知'
  if (desktop.permission === 'default') return '开启时浏览器会请求通知权限'
  if (!desktop.preferences.enabled) return '已获得浏览器权限，桌面通知已关闭'
  return realtime.connected ? '已开启，实时连接正常' : '已开启，等待工作台重新连接'
})

desktop.refresh()

async function toggle(enabled: boolean) {
  requesting.value = true
  try {
    if (!(await desktop.setEnabled(enabled))) ElMessage.warning(status.value)
  } catch {
    ElMessage.warning('浏览器未能开启桌面通知，请检查站点权限')
  } finally {
    requesting.value = false
  }
}

function sendTest() {
  try {
    if (!desktop.test()) ElMessage.warning(status.value)
  } catch {
    ElMessage.warning('浏览器未能弹出通知，请检查 Windows 和浏览器的通知设置')
  }
}
</script>

<template>
  <el-card v-if="kinds.length" shadow="never" class="desktop-settings">
    <div class="desktop-settings-heading">
      <div>
        <h3><el-icon><Bell /></el-icon>Windows 桌面通知</h3>
        <p class="muted">仅在此浏览器生效。请保持工作台标签页和 SSH 隧道在线。</p>
      </div>
      <div class="desktop-actions">
        <el-button :disabled="desktop.permission !== 'granted'" @click="sendTest">发送测试通知</el-button>
        <el-switch
          :model-value="desktop.preferences.enabled"
          :loading="requesting"
          :disabled="!desktop.preferences.enabled && (desktop.permission === 'unavailable' || desktop.permission === 'denied')"
          aria-label="启用桌面通知"
          @change="(value) => toggle(value === true)"
        />
      </div>
    </div>
    <p class="muted" role="status">{{ status }}</p>
    <div v-if="desktop.preferences.enabled" class="desktop-kinds">
      <el-checkbox
        v-for="kind in kinds"
        :key="kind"
        :model-value="!desktop.preferences.muted.includes(kind)"
        @change="(value) => desktop.setKind(kind, value === true)"
      >{{ desktopNoticeLabels[kind] }}</el-checkbox>
    </div>
  </el-card>
</template>

<style scoped>
.desktop-settings { margin-bottom: var(--xh-space-4); }
.desktop-settings-heading, .desktop-actions, h3, .desktop-kinds {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--xh-space-3);
}
.desktop-settings-heading { justify-content: space-between; }
h3 { margin: 0; font-size: 15px; }
h3 .el-icon { color: var(--xh-primary); }
p { margin: var(--xh-space-2) 0 0; font-size: 13px; }
.desktop-kinds { margin-top: var(--xh-space-2); }
.desktop-kinds .el-checkbox { margin-right: 0; }
</style>
