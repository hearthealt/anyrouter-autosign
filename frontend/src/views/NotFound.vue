<template>
  <section class="work-panel not-found" aria-labelledby="not-found-title">
    <span class="not-found__code" aria-hidden="true">404</span>
    <h1 id="not-found-title">页面未找到</h1>
    <RouterLink :to="{ name: 'dashboard' }" class="not-found__link">返回总览 <ArrowRight :size="15" aria-hidden="true" /></RouterLink>
  </section>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { ArrowRight } from 'lucide-vue-next'
</script>

<style scoped>
.not-found { display: grid; justify-items: start; gap: 8px; max-width: 560px; margin: 0 auto; padding: clamp(17px, 3vw, 30px); }
.not-found__code { color: var(--signal-deep); font-size: var(--fn-sm); font-weight: 650; font-variant-numeric: tabular-nums; }
.not-found h1 { font-size: var(--fn-2xl); }
.not-found__link { display: inline-flex; align-items: center; gap: 5px; min-height: 34px; color: var(--signal-deep); }
.not-found__link:hover { text-decoration: underline; }
</style>
