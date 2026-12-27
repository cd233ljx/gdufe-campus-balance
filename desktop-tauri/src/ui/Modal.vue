<script setup lang="ts">
import {
  DialogRoot,
  DialogContent,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
  DialogDescription,
  DialogClose,
} from 'reka-ui'
import { motion, useReducedMotion } from 'motion-v'
import { X } from '@lucide/vue'
defineProps<{ title: string; description: string; locked?: boolean }>()
defineEmits<{ close: [] }>()
const reduced = useReducedMotion()
</script>
<template>
  <DialogRoot
    :open="true"
    @update:open="
      (open) => {
        if (!open && !locked) $emit('close')
      }
    "
  >
    <DialogPortal>
      <DialogOverlay class="overlay" />
      <DialogContent
        class="modal"
        @escape-key-down="
          (e) => {
            if (locked) e.preventDefault()
          }
        "
        @pointer-down-outside="
          (e) => {
            if (locked) e.preventDefault()
          }
        "
      >
        <motion.div
          class="modal-inner"
          :initial="reduced ? false : { opacity: 0, y: 8, scale: 0.985 }"
          :animate="{ opacity: 1, y: 0, scale: 1 }"
          :transition="{ duration: 0.18, ease: 'easeOut' }"
        >
          <div class="line">
            <DialogTitle>{{ title }}</DialogTitle>
            <DialogClose class="icon-btn" aria-label="关闭" :disabled="locked"><X /></DialogClose>
          </div>
          <DialogDescription class="description">{{ description }}</DialogDescription>
          <slot />
        </motion.div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
