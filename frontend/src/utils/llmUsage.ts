import type { UsageCurrency } from '@/api/llm'

export function formatUsageAmount(value: string | null | undefined, currency: UsageCurrency) {
  if (value == null) return '—'
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '—'
  if (currency === 'credits') return `${new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 4 }).format(amount)} 额度`
  return new Intl.NumberFormat('zh-CN', {
    style: 'currency', currency, currencyDisplay: 'code', maximumFractionDigits: 4,
  }).format(amount)
}
