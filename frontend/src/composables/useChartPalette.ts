import { shallowRef, watch } from 'vue'
import { usePrefsStore } from '@/stores/prefs'

function readPalette() {
  const css = getComputedStyle(document.documentElement)
  return {
    primary: css.getPropertyValue('--xh-primary').trim(),
    muted: css.getPropertyValue('--xh-muted').trim(),
    border: css.getPropertyValue('--xh-border').trim(),
  }
}

export function useChartPalette() {
  const prefs = usePrefsStore()
  const palette = shallowRef(readPalette())
  watch(() => prefs.theme, () => { palette.value = readPalette() }, { flush: 'sync' })
  return palette
}
