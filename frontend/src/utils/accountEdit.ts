import type { Account, AccountAuthType, AccountProxyMode, PlatformAdapterType, UpdateAccountParams } from '../types'

interface LoginFields {
  login_username: string
  login_password: string
  clear_login_credentials: boolean
}

export interface AccountFormSubmit extends LoginFields {
  user_id: string
  external_user_id: string
  username: string
  display_name: string
  session_cookie: string
  auth_type: AccountAuthType
  auth_data?: Record<string, unknown>
  clear_auth_data: boolean
  note: string
  proxy_mode: AccountProxyMode
  proxy_url: string
  is_active: boolean
  platform_id: number | null
  adapter_type: PlatformAdapterType
  group_id: number | null
  notify_channel_ids: number[]
  notify_changed: boolean
}

function isTokenType(type: AccountAuthType) {
  return type === 'bearer' || type === 'new_api_refresh'
}

export function getAccountCredentialMethod(account?: Account | null): AccountAuthType {
  const runtimeType = account?.auth_type || 'none'
  if (account?.platform?.adapter_type === 'http') return runtimeType
  return account?.credential_method || (isTokenType(runtimeType) ? runtimeType : 'none')
}

function loginChanges(form: LoginFields, account?: Account | null): UpdateAccountParams {
  if (form.clear_login_credentials) return { clear_login_credentials: true }
  const patch: UpdateAccountParams = {}
  const username = form.login_username.trim()
  if (username && username !== account?.login_username?.trim()) patch.login_username = username
  if (form.login_password !== '') patch.login_password = form.login_password
  return patch
}

export function validateNewApiCredentials(
  form: LoginFields & Pick<AccountFormSubmit, 'auth_type' | 'session_cookie' | 'user_id'>,
  account?: Account | null,
) {
  const previous = account?.platform?.adapter_type === 'http' ? null : account
  const changes = loginChanges(form, previous)
  const username = changes.login_username || previous?.login_username?.trim()
  const hasPassword = changes.login_password !== undefined || previous?.has_login_credentials
  const hasLogin = !changes.clear_login_credentials && !!username && !!hasPassword
  if ((changes.login_username !== undefined || changes.login_password !== undefined) && !hasLogin) {
    throw new Error('登录账号和密码需要同时填写')
  }

  if (isTokenType(form.auth_type)) return
  const hasCookie = !!form.session_cookie.trim()
  const hasUserId = !!form.user_id.trim()
  if (!previous && !hasLogin && !(hasUserId && hasCookie)) {
    throw new Error('请填写登录账号和密码，或同时填写 User ID 和 Session Cookie')
  }
  if (hasCookie && !hasUserId && !previous?.anyrouter_user_id) {
    throw new Error('手填 Session Cookie 时需要同时填写 User ID')
  }
}

/** Leave unchanged fields out so metadata edits do not enter the platform validation path. */
export function buildAccountUpdate(account: Account, form: AccountFormSubmit): UpdateAccountParams {
  const patch: UpdateAccountParams = {}
  const isHttp = form.adapter_type === 'http'
  const platformChanged = form.platform_id !== null && form.platform_id !== account.platform?.id
  const adapterChanged = isHttp !== (account.platform?.adapter_type === 'http')
  const authChanged = form.auth_type !== getAccountCredentialMethod(account)

  if (platformChanged) patch.platform_id = form.platform_id!
  if (form.is_active !== account.is_active) patch.is_active = form.is_active
  if (form.note.trim() !== (account.note || '')) patch.note = form.note.trim()
  if ((form.group_id || 0) !== (account.group_id || 0)) patch.group_id = form.group_id || 0

  if (isHttp) {
    const externalId = form.external_user_id.trim()
    if (platformChanged || externalId !== (account.external_user_id || '')) patch.external_user_id = externalId
    if (form.username.trim() !== (account.username || '')) patch.username = form.username.trim()
    if (form.display_name.trim() !== (account.display_name || '')) patch.display_name = form.display_name.trim()
    if (form.clear_login_credentials) patch.clear_login_credentials = true
  } else {
    const userId = form.user_id.trim()
    if (userId && (platformChanged || userId !== String(account.anyrouter_user_id ?? ''))) patch.user_id = userId
    if (form.session_cookie.trim()) patch.session_cookie = form.session_cookie.trim()
    Object.assign(patch, loginChanges(form, adapterChanged ? null : account))
  }

  if (form.clear_auth_data) {
    patch.clear_auth_data = true
  } else if (authChanged || adapterChanged || (platformChanged && !isHttp) || form.auth_data) {
    patch.auth_type = form.auth_type
    if (form.auth_data) patch.auth_data = form.auth_data
  }

  const previousProxyMode = account.proxy_mode || 'direct'
  if (form.proxy_mode !== previousProxyMode) patch.proxy_mode = form.proxy_mode
  if (form.proxy_mode === 'custom' && form.proxy_url.trim()) {
    patch.proxy_url = form.proxy_url.trim()
  }
  return patch
}
