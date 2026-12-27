<script setup lang="ts">
import { SwitchRoot, SwitchThumb } from 'reka-ui'
import { motion, useReducedMotion } from 'motion-v'
defineProps<{ modelValue: boolean; label: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()
const reduced = useReducedMotion()
</script>
<template>
  <SwitchRoot
    class="switch"
    :model-value="modelValue"
    :aria-label="label"
    :disabled="disabled"
    @update:model-value="(value) => emit('update:modelValue', value)"
  >
    <SwitchThumb as-child>
      <motion.span
        class="thumb"
        :initial="false"
        :animate="{ x: modelValue ? 16 : 0 }"
        :transition="reduced ? { duration: 0 } : { type: 'spring', stiffness: 550, damping: 35 }"
      />
    </SwitchThumb>
  </SwitchRoot>
</template>
