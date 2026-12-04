<template>
  <main class="login-page">
    <div class="login-layout">
      <aside class="login-brand">
        <div class="brand-lockup"><img src="/favicon.svg" class="brand-mark" width="39" height="39" alt="" /><strong>AnyRouter</strong></div>
        <svg class="routing-art" viewBox="0 0 360 190" fill="none" aria-hidden="true" focusable="false">
          <g stroke="var(--line-strong)" stroke-width="1.3">
            <path d="M17 38h73q22 0 22 22v12q0 23 23 23h45M17 152h73q22 0 22-22v-12q0-23 23-23h45M180 95h45q23 0 23-23V60q0-22 22-22h73M180 95h45q23 0 23 23v12q0 22 22 22h73" />
            <path d="M17 95h326" />
            <circle cx="180" cy="95" r="58" stroke-dasharray="2 5" /><circle cx="180" cy="95" r="76" stroke-dasharray="2 6" />
          </g>
          <path d="M17 95h208q23 0 23-23V60q0-22 22-22h73" stroke="var(--signal)" stroke-width="2" />
          <g fill="var(--surface-raised)" stroke="var(--line-strong)" stroke-width="1.5">
            <circle cx="17" cy="38" r="5" /><circle cx="17" cy="152" r="5" /><circle cx="343" cy="95" r="5" /><circle cx="343" cy="152" r="5" />
          </g>
          <circle cx="17" cy="95" r="5" fill="var(--signal)" /><circle cx="343" cy="38" r="5" fill="var(--signal)" />
          <rect x="151" y="66" width="58" height="58" rx="16" fill="var(--surface-raised)" stroke="var(--signal)" stroke-width="1.5" />
          <path d="M181 80l-12 17h10l-1 13 14-18h-11l1-12Z" stroke="var(--signal)" stroke-linejoin="round" stroke-width="2" />
        </svg>
        <span class="brand-caption">签到管理</span>
      </aside>
      <section class="login-card" aria-labelledby="login-title">
        <h1 id="login-title">登录控制台</h1>
        <form class="login-form" @submit.prevent="handleLogin">
          <div class="field">
            <label for="login-username">用户名</label>
            <UiInput id="login-username" v-model:value="form.username" size="large" autofocus autocomplete="username" @update:value="loginError = ''">
              <template #prefix><User :size="16" /></template>
            </UiInput>
          </div>
          <div class="field">
            <label for="login-password">密码</label>
            <UiInput id="login-password" v-model:value="form.password" type="password" show-password-on="click" size="large" autocomplete="current-password" @update:value="loginError = ''">
              <template #prefix><Lock :size="16" /></template>
            </UiInput>
          </div>
          <div v-if="loginError" class="login-error" role="alert"><AlertCircle :size="16" /><span>{{ loginError }}</span></div>
          <UiButton type="primary" :loading="loading" block size="large" native-type="submit" class="login-submit">
            登录 <ArrowRight :size="16" aria-hidden="true" />
          </UiButton>
        </form>
      </section>
    </div>
  </main>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AlertCircle, ArrowRight, Lock, User } from 'lucide-vue-next'
import { UiButton, UiInput } from '../ui'
import { authApi } from '../api'
import { setToken } from '../utils/auth'
import { apiError } from '../utils/apiError'

const router = useRouter()
const route = useRoute()

const loading = ref(false)
const loginError = ref('')
const form = ref({
  username: '',
  password: ''
})

const handleLogin = async () => {
  if (loading.value) return
  if (!form.value.username.trim()) {
    window.$notify('请输入用户名', 'warning')
    return
  }
  if (!form.value.password.trim()) {
    window.$notify('请输入密码', 'warning')
    return
  }

  loading.value = true
  loginError.value = ''
  try {
    const res: any = await authApi.login({
      username: form.value.username,
      password: form.value.password
    })

    if (res.success && res.data?.access_token) {
      setToken(res.data.access_token)
      window.$notify('登录成功', 'success')
      const next = route.query.redirect
      const local = typeof next === 'string' && next.startsWith('/') && !next.startsWith('//') && !/[\\\u0000-\u0020]/.test(next)
      await router.replace(local && router.resolve(next).name !== 'login' ? next : '/')
    } else {
      const message = res.message || '登录失败'
      loginError.value = message
    }
  } catch (e: unknown) {
    const message = apiError(e, '用户名或密码错误')
    loginError.value = message
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page { display: grid; place-items: center; min-height: 100dvh; padding: 24px; }
.login-layout { display: grid; grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr); width: min(100%, 860px); min-height: 452px; overflow: hidden; border: 1px solid var(--line); border-radius: 19px; background: var(--surface-raised); }
.login-brand { display: grid; align-content: space-between; gap: 22px; padding: 28px 32px; background: var(--surface-active); color: var(--ink-max); }
.brand-lockup { display: flex; align-items: center; gap: 11px; font-size: 19px; letter-spacing: -.035em; }
.brand-mark { display: block; flex: none; width: 39px; height: 39px; }
.routing-art { width: 100%; height: auto; }
.brand-caption { color: var(--ink-muted); font-size: 13px; }
.login-card { display: grid; align-content: center; gap: 24px; padding: clamp(26px, 5vw, 57px); }
.login-card h1 { font-size: 27px; letter-spacing: -.04em; }
.login-form, .field { display: grid; }
.login-form { gap: 15px; min-width: 0; }
.field { gap: 6px; }
.field label { color: var(--ink-strong); font-weight: 570; }
.field :deep(.ui-input), .login-submit { border-radius: 8px; }
.login-submit { margin-top: 4px; }
.login-submit :deep(.ui-btn__label) { display: inline-flex; align-items: center; gap: 7px; }
.login-error { display: flex; align-items: flex-start; gap: 7px; color: var(--bad); }
.login-error svg { flex: none; }
.login-error span { min-width: 0; overflow-wrap: anywhere; }
@media (max-width: 660px) {
  .login-page { padding: 16px; }
  .login-layout { max-width: 420px; min-height: auto; grid-template-columns: 1fr; }
  .login-brand { display: flex; align-items: center; justify-content: space-between; padding: 16px 20px; }
  .routing-art { display: none; }
  .login-card { padding: 26px 20px; }
}
</style>
