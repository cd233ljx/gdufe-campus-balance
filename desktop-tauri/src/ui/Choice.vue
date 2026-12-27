<script setup lang="ts">
import {
  SelectRoot,
  SelectContent,
  SelectViewport,
  SelectTrigger,
  SelectValue,
  SelectItem,
  SelectItemText,
  SelectItemIndicator,
  SelectPortal,
  SelectIcon,
} from 'reka-ui'
import { Check, ChevronDown } from '@lucide/vue'
defineProps<{
  label: string
  choices: { value: string; name: string }[]
  modelValue?: string
  disabled?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
</script>
<template>
  <SelectRoot
    :model-value="modelValue || ''"
    :disabled="disabled"
    @update:model-value="
      (v) => {
        if (typeof v === 'string') emit('update:modelValue', v)
      }
    "
  >
    <SelectTrigger class="choice-trigger" :aria-label="label">
      <SelectValue placeholder="请选择" /><SelectIcon as-child><ChevronDown /></SelectIcon>
    </SelectTrigger>
    <SelectPortal>
      <SelectContent class="choice-list" position="popper" :side-offset="5" :collision-padding="10">
        <SelectViewport class="choice-view">
          <SelectItem v-for="c in choices" :key="c.value" :value="c.value" class="choice-item">
            <SelectItemText>{{ c.name }}</SelectItemText><SelectItemIndicator
              ><Check
            /></SelectItemIndicator>
          </SelectItem>
        </SelectViewport>
      </SelectContent>
    </SelectPortal>
  </SelectRoot>
</template>
