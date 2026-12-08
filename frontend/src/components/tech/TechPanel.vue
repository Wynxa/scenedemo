<template>
  <div class="tech-panel-wrapper">
    <div v-if="title || $slots.header" class="tech-panel-header">
      <div class="tech-section-title">
        <slot name="title">{{ title }}</slot>
      </div>
      <div v-if="$slots.status" class="tech-panel-status">
        <slot name="status" />
      </div>
      <div v-if="$slots.actions" class="tech-panel-actions">
        <slot name="actions" />
      </div>
    </div>
    <div class="tech-panel-body" :class="{ padded }">
      <slot />
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, default: '' },
  padded: { type: Boolean, default: true },
})
</script>

<style scoped>
.tech-panel-wrapper {
  position: relative;
  background: var(--panel-bg);
  border: 1px solid var(--tech-border-faint);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md), var(--inset-panel);
}

.tech-panel-wrapper::before,
.tech-panel-wrapper::after {
  content: '';
  position: absolute;
  width: 14px;
  height: 14px;
  pointer-events: none;
  z-index: 1;
}
.tech-panel-wrapper::before {
  top: -1px; left: -1px;
  border-top: 2px solid var(--cyan-500);
  border-left: 2px solid var(--cyan-500);
  border-top-left-radius: var(--radius-lg);
}
.tech-panel-wrapper::after {
  bottom: -1px; right: -1px;
  border-bottom: 2px solid var(--cyan-500);
  border-right: 2px solid var(--cyan-500);
  border-bottom-right-radius: var(--radius-lg);
}

.tech-panel-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 16px;
  border-bottom: 1px solid var(--tech-border-faint);
  position: relative;
}
.tech-panel-header::before {
  content: '';
  position: absolute;
  left: 16px;
  bottom: -1px;
  width: 32px;
  height: 2px;
  background: linear-gradient(90deg, var(--cyan-500), transparent);
}

.tech-panel-status { margin-left: auto; }
.tech-panel-actions { display: flex; gap: 8px; align-items: center; }
.tech-panel-actions + .tech-panel-status { margin-left: 0; }

.tech-panel-body.padded { padding: 14px 16px; }
</style>
