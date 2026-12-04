import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import ts from 'typescript'

const { outputText } = ts.transpileModule(readFileSync(new URL('../src/utils/accountEdit.ts', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
})
const exported = {}
new Function('exports', outputText)(exported)
const { validateNewApiCredentials, buildAccountUpdate, getAccountCredentialMethod } = exported

const account = {
  platform: { id: 3, adapter_type: 'new_api' }, is_active: true, group_id: null,
  login_username: 'user', has_login_credentials: true, anyrouter_user_id: 42, note: 'before',
}
const form = {
  platform_id: 3, adapter_type: 'new_api', is_active: true, group_id: null,
  user_id: '', session_cookie: '', login_username: 'user', login_password: '', clear_login_credentials: false,
  auth_type: 'none', clear_auth_data: false, note: 'before', proxy_mode: 'direct', proxy_url: '',
}

test('saving metadata with a prefilled username omits all unchanged credential and connection fields', () => {
  for (const authType of ['none', 'bearer', 'new_api_refresh']) {
    const previous = { ...account, auth_type: authType, has_auth_data: authType !== 'none' }
    const edited = { ...form, note: ' after ', auth_type: authType }
    assert.doesNotThrow(() => validateNewApiCredentials(edited, previous))
    assert.deepEqual(buildAccountUpdate(previous, edited), { note: 'after' })
  }
  const older = { ...account, has_login_credentials: false }
  assert.doesNotThrow(() => validateNewApiCredentials(form, older))
  assert.deepEqual(buildAccountUpdate(older, { ...form, group_id: 5 }), { group_id: 5 })
  assert.deepEqual(buildAccountUpdate(account, form), {})
})

test('a saved login can update just the username or password without sending the other field', () => {
  const usernameOnly = { ...form, login_username: 'new-user' }
  const passwordOnly = { ...form, login_password: '  new pass  ' }
  assert.doesNotThrow(() => validateNewApiCredentials(usernameOnly, account))
  assert.doesNotThrow(() => validateNewApiCredentials(passwordOnly, account))
  assert.deepEqual(buildAccountUpdate(account, usernameOnly), { login_username: 'new-user' })
  assert.deepEqual(buildAccountUpdate(account, passwordOnly), { login_password: '  new pass  ' })
  assert.throws(() => validateNewApiCredentials(usernameOnly, { ...account, has_login_credentials: false }), /同时填写/)
})

test('new accounts still require a complete chosen credential', () => {
  assert.throws(() => validateNewApiCredentials(form, null), /同时填写/)
  assert.throws(() => validateNewApiCredentials({ ...form, login_username: '', login_password: 'pass' }, null), /同时填写/)
  assert.doesNotThrow(() => validateNewApiCredentials({ ...form, login_password: 'pass' }, null))
  assert.doesNotThrow(() => validateNewApiCredentials({ ...form, login_username: '', user_id: '42', session_cookie: 'session' }, null))
})

test('HTTP metadata edits and retained custom proxies are not sent as authentication changes', () => {
  const previous = {
    ...account, platform: { id: 3, adapter_type: 'http' },
    external_user_id: 'external', username: 'Local name', display_name: 'Shown', auth_type: 'basic', proxy_mode: 'custom',
  }
  const edited = {
    ...form, adapter_type: 'http', external_user_id: 'external', username: 'Local name', display_name: 'Shown',
    auth_type: 'basic', proxy_mode: 'custom', note: 'updated',
  }
  assert.deepEqual(buildAccountUpdate(previous, edited), { note: 'updated' })
  assert.deepEqual(buildAccountUpdate(previous, { ...edited, note: 'before', proxy_mode: 'direct' }), { proxy_mode: 'direct' })
})

test('password login with an automatically issued token is edited as password login', () => {
  const previous = { ...account, credential_method: 'none', auth_type: 'new_api_refresh', has_auth_data: true }
  assert.equal(getAccountCredentialMethod(previous), 'none')
  assert.deepEqual(buildAccountUpdate(previous, { ...form, note: 'updated' }), { note: 'updated' })
  assert.deepEqual(buildAccountUpdate(previous, { ...form, login_password: 'replacement' }), { login_password: 'replacement' })
})

test('adding a proxy to an account with an automatically issued token only submits the proxy settings', () => {
  const previous = { ...account, credential_method: 'none', auth_type: 'new_api_refresh', has_auth_data: true }
  const proxy_url = 'http://proxy.invalid:8080'
  const edited = { ...form, proxy_mode: 'custom', proxy_url }
  assert.deepEqual(buildAccountUpdate(previous, edited), { proxy_mode: 'custom', proxy_url })
})

test('a saved manual token method is kept even with fallback login and a different runtime scheme', () => {
  for (const method of ['bearer', 'new_api_refresh']) {
    const previous = { ...account, credential_method: method, auth_type: 'none', has_auth_data: false }
    assert.equal(getAccountCredentialMethod(previous), method)
    assert.deepEqual(buildAccountUpdate(previous, { ...form, auth_type: method, note: 'updated' }), { note: 'updated' })
    assert.deepEqual(buildAccountUpdate(previous, form), { auth_type: 'none' })
  }
})

test('switching from password to manual refresh submits a choice even if the runtime scheme was already refresh', () => {
  const previous = { ...account, credential_method: 'none', auth_type: 'new_api_refresh', has_auth_data: true }
  const auth_data = { refresh_token: 'manual.fixture' }
  assert.deepEqual(buildAccountUpdate(previous, { ...form, auth_type: 'new_api_refresh', auth_data }), {
    auth_type: 'new_api_refresh', auth_data,
  })
})
