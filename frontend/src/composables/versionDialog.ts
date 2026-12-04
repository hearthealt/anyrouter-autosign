import type { InjectionKey } from 'vue'

/** Opens the single update dialog owned by the site shell. */
export const openVersionDialogKey: InjectionKey<() => void> = Symbol('open-version-dialog')
