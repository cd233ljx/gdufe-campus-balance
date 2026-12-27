<script setup lang="ts">
import { computed } from 'vue'
import NumberFlow from '@number-flow/vue'
import { useReducedMotion } from 'motion-v'
import { display } from '../data'
const props = withDefaults(
  defineProps<{ value?: string | number | null; unit: string; decimals?: number }>(),
  { decimals: 2 },
)
const reduced = useReducedMotion()
const text = computed(() => display(props.value, props.decimals))
const format = computed(() => ({
  minimumFractionDigits: props.decimals,
  maximumFractionDigits: props.decimals,
  useGrouping: false as const,
}))
</script>
<template>
  <span class="amount">
    <span class="sr-only">{{ text }} {{ unit }}</span>
    <NumberFlow
      v-if="text !== '—'"
      aria-hidden="true"
      :value="Number(text)"
      :format="format"
      locales="zh-CN"
      :animated="!reduced"
      :spin-timing="{ duration: 420, easing: 'cubic-bezier(.22,1,.36,1)' }"
    />
    <span v-else aria-hidden="true">—</span>
    <small aria-hidden="true">{{ unit }}</small>
  </span>
</template>
