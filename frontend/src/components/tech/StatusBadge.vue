<template>
  <span class="status-badge" :class="tone"><slot /></span>
</template>

<script setup>
defineProps({
  tone: { type: String, default: 'cyan' }, // success / warning / danger / info / cyan
})
</script>
