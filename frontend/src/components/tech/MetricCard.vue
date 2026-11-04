<template>
  <div class="metric-card" :class="[tone, { clickable }]">
    <div class="metric-value">
      <span class="mv-num">{{ displayValue }}</span>
      <span v-if="unit" class="mv-unit">{{ unit }}</span>
    </div>
    <div class="metric-label">
      <slot name="label">{{ label }}</slot>
    </div>
    <div v-if="$slots.extra" class="metric-extra">
      <slot name="extra" />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  value: { type: [Number, String], default: 0 },
  label: { type: String, default: '' },
  unit: { type: String, default: '' },
  tone: { type: String, default: 'cyan' }, // cyan / success / warning / danger
  clickable: { type: Boolean, default: false },
})

const displayValue = computed(() => {
  if (typeof props.value === 'number' && Number.isFinite(props.value)) {
    return props.value.toLocaleString()
  }
  return props.value
})
</script>

<style scoped>
.metric-card {
  position: relative;
  background: var(--panel-bg);
  border: 1px solid var(--tech-border-faint);
  border-radius: var(--radius-lg);
  padding: 14px 18px;
  overflow: hidden;
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast), transform var(--transition-fast);
}
.metric-card::before {
  content: '';
  position: absolute;
  left: 0; top: 0; bottom: 0;
  width: 3px;
  background: linear-gradient(180deg, var(--cyan-400), var(--blue-500));
  opacity: 0.85;
}
.metric-card.clickable { cursor: pointer; }
.metric-card:hover {
  border-color: var(--tech-border);
  box-shadow: var(--shadow-md), var(--glow-cyan-soft);
  transform: translateY(-1px);
}

.metric-card.success::before { background: linear-gradient(180deg, #21d6a3, #0f8a6c); }
.metric-card.warning::before { background: linear-gradient(180deg, #ffb84d, #cc8420); }
.metric-card.danger::before { background: linear-gradient(180deg, #ff5c68, #cc3038); }

.metric-value {
  font-family: var(--font-mono);
  line-height: 1.1;
  display: flex;
  align-items: baseline;
  gap: 4px;
}
.mv-num {
  font-size: 26px;
  font-weight: 700;
  color: var(--tech-text-primary);
}
.mv-unit { font-size: 12px; color: var(--tech-text-secondary); }

.metric-card.success .mv-num { color: #21d6a3; }
.metric-card.warning .mv-num { color: #ffb84d; }
.metric-card.danger .mv-num { color: #ff5c68; }

.metric-label {
  font-size: var(--text-xs);
  color: var(--tech-text-secondary);
  margin-top: 4px;
  letter-spacing: 0.5px;
}
.metric-extra { margin-top: 8px; font-size: 12px; color: var(--tech-text-secondary); }
</style>
