<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { addGrant, listAccounts, removeGrant, type Account } from '@/api/account'
import { listUserStoreGrants, type StoreRole, type UserOut } from '@/api/system'
import { useMobile } from '@/composables/useMobile'

const user = defineModel<UserOut | null>({ required: true })
const mobile = useMobile()
const shops = ref<Account[]>([])
const roles = ref<Record<number, StoreRole>>({})
const loading = ref(false)
const saving = ref<number | null>(null)

watch(user, async (member) => {
  if (!member) return
  loading.value = true
  shops.value = []
  roles.value = {}
  try {
    const [accounts, grants] = await Promise.all([listAccounts(), listUserStoreGrants(member.id)])
    if (user.value?.id !== member.id) return
    shops.value = accounts
    roles.value = Object.fromEntries(grants.flatMap(({ account_id, store_role }) => store_role ? [[account_id, store_role]] : []))
  } catch {
    // The API client displays the request error.
  } finally {
    if (user.value?.id === member.id) loading.value = false
  }
})

async function save(accountId: number, value: unknown) {
  const member = user.value
  if (!member || saving.value !== null) return
  saving.value = accountId
  try {
    if (value === 'support' || value === 'operations') {
      await addGrant(accountId, member.id, value)
      if (user.value?.id === member.id) roles.value[accountId] = value
    } else if (value === 'none') {
      await removeGrant(accountId, member.id)
      if (user.value?.id === member.id) delete roles.value[accountId]
    }
    ElMessage.success('店铺权限已更新')
  } catch {
    // Keep displaying the last saved role.
  } finally {
    saving.value = null
  }
}
</script>

<template>
  <el-dialog :model-value="!!user" :title="`店铺权限 · ${user?.username || ''}`" width="560px" :fullscreen="mobile"
    :before-close="(close: () => void) => { if (saving === null) close() }" @update:model-value="(open) => { if (!open) user = null }">
    <div v-loading="loading" class="grants">
      <p>客服可查看并回复本店消息。运营可查看本店商品、订单和复盘。</p>
      <el-empty v-if="!loading && !shops.length" description="还没有已接入的店铺" :image-size="55" />
      <div v-for="shop in shops" :key="shop.id" class="shop-row">
        <strong>{{ shop.remark || shop.nickname || shop.unb }}</strong>
        <el-select :model-value="roles[shop.id] ?? 'none'" :disabled="saving !== null" :loading="saving === shop.id"
          :aria-label="`${shop.remark || shop.nickname || shop.unb}的岗位`" @change="(value) => save(shop.id, value)">
          <el-option label="无权限" value="none" />
          <el-option label="客服" value="support" />
          <el-option label="运营" value="operations" />
        </el-select>
      </div>
    </div>
    <template #footer><el-button :disabled="saving !== null" @click="user = null">完成</el-button></template>
  </el-dialog>
</template>

<style scoped>
.grants { min-height: 84px; }
.grants p { margin: 0 0 10px; color: var(--xh-muted); }
.shop-row { display: grid; grid-template-columns: minmax(0,1fr) minmax(110px, 150px); align-items: center; gap: 10px; padding: 10px 0; border-top: 1px solid var(--xh-border); }
.shop-row strong { overflow-wrap: anywhere; }
</style>
