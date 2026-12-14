<template>
  <UiLoading :show="loading">
    <div class="settings-pane notify-templates">
      <header class="pane-head">
        <div class="head-left">
          <h2 class="pane-title">通知模板</h2>
          <UiTag v-if="isDirty" size="small" type="warning">未保存</UiTag>
          <UiTag v-else-if="customized[activeKind]" size="small" type="info">已自定义</UiTag>
          <UiTag v-else size="small" type="default">默认模板</UiTag>
        </div>
        <div class="pane-actions">
          <UiConfirm v-if="customized[activeKind] || isDirty" @positive-click="handleReset">
            <template #trigger>
              <UiButton size="small" :disabled="saving || resetting">
                <template #icon><RotateCcw /></template>
                恢复默认
              </UiButton>
            </template>
            确定将「{{ activeKindLabel }}」恢复为系统默认模板？
          </UiConfirm>
          <UiButton type="primary" size="small" :loading="saving" :disabled="!loaded" @click="handleSave">
            <template #icon><Save /></template>
            保存模板
          </UiButton>
        </div>
      </header>

      <div class="kind-bar">
        <div class="kind-tabs" role="tablist" aria-label="通知类型">
          <button
            v-for="item in kindItems"
            :key="item.value"
            type="button"
            role="tab"
            class="kind-tab"
            :class="{ 'is-active': activeKind === item.value }"
            :aria-selected="activeKind === item.value"
            @click="selectKind(item.value)"
          >
            <span>{{ item.label }}</span>
            <span
              v-if="dirtyMap[item.value]"
              class="kind-dot is-dirty"
              title="有未保存修改"
              aria-label="未保存"
            />
            <span
              v-else-if="customized[item.value]"
              class="kind-dot is-custom"
              title="已自定义"
              aria-label="已自定义"
            />
          </button>
        </div>
        <span class="kind-desc">{{ activeKindDesc }}</span>
      </div>

      <div v-if="loaded && activeDraft" class="tpl-workspace">
        <!-- 左侧：编辑区 -->
        <section class="tpl-editor" aria-label="模板配置">
          <!-- 快捷预设与配色 -->
          <div class="editor-card">
            <div class="editor-card__head">
              <span class="editor-card__title">预设与配色</span>
              <span class="editor-card__hint">点击即预览</span>
            </div>

            <div v-if="currentPresets.length" class="preset-grid">
              <button
                v-for="preset in currentPresets"
                :key="preset.id"
                type="button"
                class="preset-card"
                :class="{ 'is-active': activePresetId === preset.id }"
                :title="`${preset.name}：${preset.desc}`"
                @click="applyPreset(preset)"
              >
                <div class="preset-card__top">
                  <Sparkles :size="12" />
                  <strong>{{ preset.name }}</strong>
                </div>
                <span class="preset-card__desc">{{ preset.desc }}</span>
              </button>
            </div>

            <div class="theme-picker">
              <span class="theme-picker__label">配色</span>
              <div class="theme-pills" role="radiogroup" aria-label="卡片配色风格">
                <button
                  v-for="t in themeOptions"
                  :key="t.value"
                  type="button"
                  role="radio"
                  class="theme-pill"
                  :class="{ 'is-active': activeDraft.theme_style === t.value }"
                  :aria-checked="activeDraft.theme_style === t.value"
                  @click="activeDraft.theme_style = t.value"
                >
                  <span class="theme-swatch" :style="{ background: t.swatch }" />
                  <span>{{ t.label }}</span>
                </button>
              </div>
            </div>
          </div>

          <!-- 文案与变量 -->
          <div class="editor-card">
            <div class="editor-card__head">
              <span class="editor-card__title">标题与文案</span>
              <span class="editor-card__hint">点变量插入光标处</span>
            </div>

            <div class="var-chips" aria-label="可用变量">
              <button
                v-for="item in currentVariables"
                :key="item.key"
                type="button"
                class="var-chip"
                :title="`${item.label}（示例：${item.example}）`"
                @mousedown.prevent
                @click="insertVariable(item.key)"
              >
                <code>{{ '{' + item.key + '}' }}</code>
                <span>{{ item.label }}</span>
              </button>
            </div>

            <div class="field-stack">
              <div class="form-item" @focusin="trackFocus('title', $event)">
                <div class="label-row">
                  <label :for="`tpl-${activeKind}-title`">标题</label>
                  <span class="char-count tabular">{{ (activeDraft.title || '').length }}/120</span>
                </div>
                <UiInput
                  :id="`tpl-${activeKind}-title`"
                  v-model:value="activeDraft.title"
                  size="small"
                  :maxlength="120"
                  placeholder="通知标题模板"
                />
              </div>

              <div class="form-item" @focusin="trackFocus('subtitle', $event)">
                <div class="label-row">
                  <label :for="`tpl-${activeKind}-subtitle`">副标题</label>
                  <span class="char-count tabular">{{ (activeDraft.subtitle || '').length }}/180</span>
                </div>
                <UiInput
                  :id="`tpl-${activeKind}-subtitle`"
                  v-model:value="activeDraft.subtitle"
                  size="small"
                  :maxlength="180"
                  placeholder="留空则显示时间"
                />
              </div>

              <div class="form-item" @focusin="trackFocus('header_text', $event)">
                <div class="label-row">
                  <label :for="`tpl-${activeKind}-header`">补充说明</label>
                  <span class="char-count tabular">{{ (activeDraft.header_text || '').length }}/600</span>
                </div>
                <UiInput
                  :id="`tpl-${activeKind}-header`"
                  v-model:value="activeDraft.header_text"
                  type="textarea"
                  :rows="2"
                  size="small"
                  :maxlength="600"
                  placeholder="可选，显示在内容上方"
                />
              </div>

              <div v-if="activeKind === 'alert'" class="form-item" @focusin="trackFocus('suggestion', $event)">
                <div class="label-row">
                  <label for="tpl-alert-suggestion">处理建议</label>
                  <span class="char-count tabular">{{ (drafts.alert.suggestion || '').length }}/600</span>
                </div>
                <UiInput
                  id="tpl-alert-suggestion"
                  v-model:value="drafts.alert.suggestion"
                  type="textarea"
                  :rows="2"
                  size="small"
                  :maxlength="600"
                  placeholder="底部排查建议"
                />
              </div>

              <div class="form-row-2">
                <div class="form-item" @focusin="trackFocus('footer_text', $event)">
                  <div class="label-row">
                    <label :for="`tpl-${activeKind}-footer`">页脚</label>
                  </div>
                  <UiInput
                    :id="`tpl-${activeKind}-footer`"
                    v-model:value="activeDraft.footer_text"
                    size="small"
                    :maxlength="180"
                    placeholder="底部署名"
                  />
                </div>
                <div class="form-item" @focusin="trackFocus('panel_url', $event)">
                  <div class="label-row">
                    <label :for="`tpl-${activeKind}-url`">面板链接</label>
                    <button
                      v-if="currentOriginUrl"
                      type="button"
                      class="inline-link-btn"
                      @click="fillCurrentOrigin"
                    >当前地址</button>
                  </div>
                  <UiInput
                    :id="`tpl-${activeKind}-url`"
                    v-model:value="activeDraft.panel_url"
                    type="url"
                    size="small"
                    :maxlength="512"
                    placeholder="https://panel.example.com"
                  />
                </div>
              </div>
            </div>
          </div>

          <!-- 展示模块开关 -->
          <div class="editor-card">
            <div class="editor-card__head">
              <span class="editor-card__title">显示内容</span>
            </div>

            <!-- 签到通知开关 -->
            <template v-if="activeKind === 'sign'">
              <div class="toggle-grid">
                <label class="toggle-cell" title="4 格统计卡、完成率进度条与累计奖励">
                  <span class="toggle-label">统计与完成率</span>
                  <UiSwitch v-model:value="drafts.sign.show_summary" size="small" />
                </label>

                <label class="toggle-cell" title="逐个展示账号签到状态，失败项自动置顶">
                  <span class="toggle-label">账号明细</span>
                  <UiSwitch v-model:value="drafts.sign.show_accounts" size="small" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.sign.show_accounts }" title="账号较多时仅列出失败项">
                  <span class="toggle-label">仅显示失败</span>
                  <UiSwitch v-model:value="drafts.sign.show_only_failed" size="small" :disabled="!drafts.sign.show_accounts" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.sign.show_accounts }" title="在账号旁标记所属平台">
                  <span class="toggle-label">所属平台</span>
                  <UiSwitch v-model:value="drafts.sign.show_platform" size="small" :disabled="!drafts.sign.show_accounts" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.sign.show_accounts }" title="显示各成功账号本次获得的奖励">
                  <span class="toggle-label">本次奖励</span>
                  <UiSwitch v-model:value="drafts.sign.show_reward" size="small" :disabled="!drafts.sign.show_accounts" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.sign.show_accounts }" title="显示账号签到后的最新缓存余额">
                  <span class="toggle-label">当前余额</span>
                  <UiSwitch v-model:value="drafts.sign.show_balance" size="small" :disabled="!drafts.sign.show_accounts" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.sign.show_accounts }" title="展示失败报错及重试次数">
                  <span class="toggle-label">失败与重试</span>
                  <UiSwitch v-model:value="drafts.sign.show_failure_reason" size="small" :disabled="!drafts.sign.show_accounts" />
                </label>

                <label class="toggle-cell" title="全部成功时静默跳过，仅存在失败账号时发送">
                  <span class="toggle-label">仅失败时推送</span>
                  <UiSwitch v-model:value="drafts.sign.notify_only_on_failure" size="small" />
                </label>
              </div>

              <div class="extra-row">
                <div class="extra-row__inline">
                  <div class="extra-row__item">
                    <span>明细上限</span>
                    <UiNumberInput
                      v-model:value="drafts.sign.max_accounts"
                      :min="1"
                      :max="100"
                      size="small"
                      :disabled="!drafts.sign.show_accounts"
                      style="width: 72px;"
                    />
                    <span>条</span>
                  </div>
                  <label class="extra-row__mini-switch">
                    <span>时间戳</span>
                    <UiSwitch v-model:value="drafts.sign.show_time" size="small" />
                  </label>
                </div>
                <label class="extra-row__switch" title="关闭时微信匿名详情页使用脱敏编号（账号 01），保护分享链接隐私">
                  <span class="extra-row__copy">
                    <strong>微信详情显示真实账号</strong>
                    <span>关闭时匿名脱敏</span>
                  </span>
                  <UiSwitch v-model:value="drafts.sign.wechat_show_real_names" size="small" />
                </label>
              </div>
            </template>

            <!-- 异常通知开关 -->
            <template v-else-if="activeKind === 'alert'">
              <div class="toggle-grid">
                <label class="toggle-cell">
                  <span class="toggle-label">所属平台</span>
                  <UiSwitch v-model:value="drafts.alert.show_platform" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">异常原因</span>
                  <UiSwitch v-model:value="drafts.alert.show_error" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">当前余额</span>
                  <UiSwitch v-model:value="drafts.alert.show_balance" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">账号分组</span>
                  <UiSwitch v-model:value="drafts.alert.show_group" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">检测时间</span>
                  <UiSwitch v-model:value="drafts.alert.show_last_check" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">处理建议</span>
                  <UiSwitch v-model:value="drafts.alert.show_suggestion" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">时间戳</span>
                  <UiSwitch v-model:value="drafts.alert.show_time" size="small" />
                </label>
              </div>

              <div class="extra-row">
                <label class="extra-row__switch" title="开启后微信模板与详情页展示具体账号与报错">
                  <span class="extra-row__copy">
                    <strong>微信详情显示真实账号</strong>
                    <span>关闭时匿名脱敏</span>
                  </span>
                  <UiSwitch v-model:value="drafts.alert.wechat_show_real_names" size="small" />
                </label>
              </div>
            </template>

            <!-- 测试通知开关 -->
            <template v-else>
              <div class="toggle-grid">
                <label class="toggle-cell" title="测试推送时附带模拟签到统计与明细卡片">
                  <span class="toggle-label">模拟签到卡片</span>
                  <UiSwitch v-model:value="drafts.test.use_sample_sign_preview" size="small" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">渠道信息</span>
                  <UiSwitch v-model:value="drafts.test.show_channel_info" size="small" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.test.use_sample_sign_preview }">
                  <span class="toggle-label">所属平台</span>
                  <UiSwitch v-model:value="drafts.test.show_platform" size="small" :disabled="!drafts.test.use_sample_sign_preview" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.test.use_sample_sign_preview }">
                  <span class="toggle-label">奖励金额</span>
                  <UiSwitch v-model:value="drafts.test.show_reward" size="small" :disabled="!drafts.test.use_sample_sign_preview" />
                </label>

                <label class="toggle-cell" :class="{ 'is-dim': !drafts.test.use_sample_sign_preview }">
                  <span class="toggle-label">当前余额</span>
                  <UiSwitch v-model:value="drafts.test.show_balance" size="small" :disabled="!drafts.test.use_sample_sign_preview" />
                </label>

                <label class="toggle-cell">
                  <span class="toggle-label">时间戳</span>
                  <UiSwitch v-model:value="drafts.test.show_time" size="small" />
                </label>
              </div>

              <div class="extra-row">
                <label class="extra-row__switch" title="关闭时微信详情页显示「演示账号 01」">
                  <span class="extra-row__copy">
                    <strong>微信详情显示示例账号</strong>
                    <span>关闭时匿名脱敏</span>
                  </span>
                  <UiSwitch v-model:value="drafts.test.wechat_show_real_names" size="small" />
                </label>
              </div>
            </template>
          </div>
        </section>

        <!-- 右侧：实时多渠道预览与试发 -->
        <aside class="tpl-preview" aria-label="实时预览">
          <div class="preview-shell">
            <div class="preview-toolbar">
              <div class="preview-toolbar__top">
                <span class="preview-title">
                  <Eye :size="15" />
                  实时预览
                </span>
                <div class="preview-toolbar__controls">
                  <UiSelect
                    :value="previewChannel"
                    :options="previewChannelOptions"
                    size="small"
                    aria-label="预览渠道格式"
                    class="preview-channel-select"
                    @update:value="selectPreviewChannel"
                  />
                  <UiButton
                    size="small"
                    quaternary
                    :disabled="!preview"
                    title="复制当前渠道渲染内容"
                    aria-label="复制预览内容"
                    @click="handleCopyPreview"
                  >
                    <template #icon>
                      <Check v-if="copiedPreview" />
                      <Copy v-else />
                    </template>
                  </UiButton>
                </div>
              </div>

              <!-- 模拟场景切换（签到/异常） -->
              <div v-if="currentScenarios.length > 1" class="scenario-bar" role="group" aria-label="模拟场景">
                <span class="scenario-label">场景</span>
                <div class="scenario-pills">
                  <button
                    v-for="s in currentScenarios"
                    :key="s.value"
                    type="button"
                    class="scenario-pill"
                    :class="{ 'is-active': activeScenario === s.value }"
                    @click="activeScenario = s.value"
                  >{{ s.label }}</button>
                </div>
              </div>

              <!-- 渠道试发栏 -->
              <div v-if="enabledChannelOptions.length > 0" class="test-send-bar">
                <UiSelect
                  v-model:value="testChannelId"
                  :options="enabledChannelOptions"
                  size="small"
                  placeholder="选择推送渠道"
                  aria-label="测试发送渠道"
                  class="test-channel-select"
                />
                <UiButton
                  size="small"
                  :loading="sendingTest"
                  :disabled="!testChannelId"
                  @click="handleTestSend"
                >
                  <template #icon><Send /></template>
                  发送示例
                </UiButton>
              </div>
              <div v-else class="no-channel-hint">
                <span>暂无已启用渠道</span>
                <button type="button" class="inline-link-btn" @click="goToChannels">去配置 →</button>
              </div>
            </div>

            <div class="preview-stage" :class="{ 'is-updating': previewLoading }">
              <template v-if="preview">
                <!-- 邮箱 / PushPlus HTML 预览 -->
                <div v-if="previewChannel === 'email'" class="preview-email-shell">
                  <div class="email-top-bar">
                    <span class="email-subject" :title="preview.title">{{ preview.title }}</span>
                    <div class="viewport-switch" role="group" aria-label="预览视口">
                      <button
                        type="button"
                        class="vp-btn"
                        :class="{ 'is-active': emailViewport === 'desktop' }"
                        title="桌面端宽度"
                        @click="emailViewport = 'desktop'"
                      >
                        <Monitor :size="13" />
                        <span>桌面</span>
                      </button>
                      <button
                        type="button"
                        class="vp-btn"
                        :class="{ 'is-active': emailViewport === 'mobile' }"
                        title="手机端宽度 (375px)"
                        @click="emailViewport = 'mobile'"
                      >
                        <Smartphone :size="13" />
                        <span>手机</span>
                      </button>
                    </div>
                  </div>
                  <div class="email-canvas" :class="{ 'is-mobile': emailViewport === 'mobile' }">
                    <iframe
                      class="email-iframe"
                      title="邮件与 PushPlus 通知预览"
                      sandbox=""
                      :srcdoc="preview.html"
                    />
                  </div>
                </div>

                <!-- 飞书交互卡片预览 -->
                <div v-else-if="previewChannel === 'feishu'" class="preview-feishu">
                  <div class="feishu-card">
                    <div class="feishu-header" :class="`tpl-${preview.feishu_card.header.template}`">
                      {{ preview.feishu_card.header.title.content }}
                    </div>
                    <div class="feishu-body">
                      <template v-for="(el, idx) in preview.feishu_card.elements" :key="idx">
                        <hr v-if="el.tag === 'hr'" class="feishu-hr" />
                        <div v-else-if="el.tag === 'div' && el.fields" class="feishu-fields">
                          <div
                            v-for="(f, fi) in el.fields"
                            :key="fi"
                            class="feishu-field"
                            :class="{ 'is-wide': !f.is_short }"
                            v-html="formatLarkMd(f.text?.content || '')"
                          />
                        </div>
                        <div
                          v-else-if="el.tag === 'div' && el.text"
                          class="feishu-div"
                          v-html="formatLarkMd(el.text.content || '')"
                        />
                        <div v-else-if="el.tag === 'action'" class="feishu-actions">
                          <span
                            v-for="(act, ai) in el.actions || []"
                            :key="ai"
                            class="feishu-btn"
                          >{{ act.text?.content || '查看详情' }}</span>
                        </div>
                        <div v-else-if="el.tag === 'note'" class="feishu-note">
                          {{ (el.elements || []).map((n: any) => n.content).join(' ') }}
                        </div>
                      </template>
                    </div>
                  </div>
                </div>

                <!-- 钉钉 / 企业微信 Markdown 预览 -->
                <div v-else-if="previewChannel === 'dingtalk' || previewChannel === 'wechat_work'" class="preview-md-wrap">
                  <div class="md-mode-bar">
                    <span class="md-badge">
                      {{ previewChannel === 'dingtalk' ? '钉钉机器人 · Markdown' : '企业微信 · Markdown' }}
                    </span>
                    <button type="button" class="md-raw-toggle" @click="showRawMarkdown = !showRawMarkdown">
                      {{ showRawMarkdown ? '查看渲染效果' : '查看 Markdown 源码' }}
                    </button>
                  </div>
                  <pre v-if="showRawMarkdown" class="md-raw">{{ activeMarkdown }}</pre>
                  <div v-else class="md-bubble" v-html="formatBotMarkdown(activeMarkdown)" />
                </div>

                <!-- 微信公众号模板消息 + 详情页预览 -->
                <div v-else-if="previewChannel === 'wechat_mp'" class="preview-wechat">
                  <div class="wx-card">
                    <div class="wx-card__head">
                      <span class="wx-app">服务通知 · 微信公众号</span>
                      <span class="wx-privacy-pill" :class="{ 'is-real': activeDraft.wechat_show_real_names }">
                        {{ activeDraft.wechat_show_real_names ? '真实明细模式' : '隐私脱敏模式' }}
                      </span>
                    </div>
                    <div class="wx-card__title">任务执行结果通知</div>
                    <dl class="wx-kv">
                      <div><dt>执行结果</dt><dd>{{ preview.wechat_mp.keywords.keyword1 }}</dd></div>
                      <div><dt>平台名称</dt><dd>{{ preview.wechat_mp.keywords.keyword2 }}</dd></div>
                      <div><dt>通知时间</dt><dd>{{ preview.wechat_mp.keywords.keyword3 }}</dd></div>
                      <div><dt>结果摘要</dt><dd>{{ preview.wechat_mp.keywords.keyword4 }}</dd></div>
                    </dl>
                    <div class="wx-card__foot">
                      <span>查看详情</span>
                      <ChevronRight :size="14" />
                    </div>
                  </div>

                  <div class="wx-detail-label">点击后打开的详情页预览</div>
                  <div class="wx-detail-card">
                    <div class="wx-detail-bar" :class="`lvl-${preview.level}`" />
                    <div class="wx-detail-head">
                      <h4>{{ preview.wechat_mp.detail.title }}</h4>
                      <p>{{ preview.wechat_mp.detail.subtitle || preview.wechat_mp.detail.sent_at.replace('T', ' ') }}</p>
                    </div>
                    <p v-if="preview.wechat_mp.detail.content" class="wx-detail-copy">{{ preview.wechat_mp.detail.content }}</p>
                    <template v-if="preview.wechat_mp.detail.summary">
                      <dl class="wx-detail-metrics">
                        <div><dt>账号</dt><dd>{{ preview.wechat_mp.detail.summary.total }}</dd></div>
                        <div><dt>成功</dt><dd class="ok">{{ preview.wechat_mp.detail.summary.success }}</dd></div>
                        <div><dt>已签</dt><dd>{{ preview.wechat_mp.detail.summary.already_signed }}</dd></div>
                        <div><dt>失败</dt><dd :class="{ bad: preview.wechat_mp.detail.summary.failed > 0 }">{{ preview.wechat_mp.detail.summary.failed }}</dd></div>
                      </dl>
                      <div class="wx-detail-reward">
                        <span>签到奖励</span>
                        <strong>{{ preview.wechat_mp.detail.summary.reward }}</strong>
                      </div>
                    </template>
                    <ul v-if="preview.wechat_mp.detail.facts?.length" class="wx-detail-facts">
                      <li v-for="(f, i) in preview.wechat_mp.detail.facts" :key="i">
                        <span>{{ f.label }}</span>
                        <strong :class="f.emphasis">{{ f.value }}</strong>
                      </li>
                    </ul>
                    <ul v-if="preview.wechat_mp.detail.accounts?.length" class="wx-detail-accounts">
                      <li v-for="(acc, i) in preview.wechat_mp.detail.accounts" :key="i">
                        <div class="wx-acc-row">
                          <span class="wx-acc-name">
                            <strong>{{ acc.name }}</strong>
                            <span v-if="acc.platform" class="wx-chip">{{ acc.platform }}</span>
                          </span>
                          <span class="wx-state" :class="acc.status">{{ statusLabel[acc.status] }}</span>
                        </div>
                        <div v-if="(acc.status === 'success' && acc.message) || acc.balance" class="wx-acc-meta">
                          <span v-if="acc.status === 'success' && acc.message" class="ok">奖励 {{ acc.message }}</span>
                          <span v-if="acc.balance">余额 {{ acc.balance }}</span>
                        </div>
                        <p v-if="acc.status === 'failed' && acc.message" class="wx-acc-err">{{ acc.message }}</p>
                      </li>
                    </ul>
                    <div v-if="preview.wechat_mp.detail.suggestion" class="wx-detail-tip">
                      <strong>处理建议</strong>
                      {{ preview.wechat_mp.detail.suggestion }}
                    </div>
                    <div v-if="preview.wechat_mp.detail.footer" class="wx-detail-foot">
                      {{ preview.wechat_mp.detail.footer }}
                    </div>
                  </div>
                </div>
              </template>
              <div v-else class="preview-empty">正在生成实时预览…</div>
            </div>
          </div>
        </aside>
      </div>
    </div>
  </UiLoading>
</template>

<script setup lang="ts">
import { computed, inject, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { routerKey } from 'vue-router'
import { Check, ChevronRight, Copy, Eye, Monitor, RotateCcw, Save, Send, Smartphone, Sparkles } from 'lucide-vue-next'
import { notifyApi, notifyTemplateApi } from '../../api'
import { UiButton, UiConfirm, UiInput, UiLoading, UiNumberInput, UiSelect, UiSwitch, UiTag } from '../../ui'
import type {
  NotifyChannel,
  NotifyTemplateKind,
  NotifyTemplateMap,
  NotifyTemplatePreset,
  NotifyTemplatePreviewBundle,
  NotifyTemplateVariable,
  NotifyThemeStyle,
  SelectOption,
} from '../../types'
import { copyToClipboard, escapeHtml, getChannelTypeName } from '../../utils'
import { apiError } from '../../utils/apiError'

type PreviewChannel = 'email' | 'feishu' | 'dingtalk' | 'wechat_work' | 'wechat_mp'

const kindItems: { value: NotifyTemplateKind; label: string }[] = [
  { value: 'sign', label: '签到通知' },
  { value: 'alert', label: '异常通知' },
  { value: 'test', label: '测试通知' },
]

const kindMeta: Record<NotifyTemplateKind, { label: string; desc: string }> = {
  sign: { label: '签到通知', desc: '定时签到与重试汇总' },
  alert: { label: '异常通知', desc: '健康检查凭证告警' },
  test: { label: '测试通知', desc: '渠道连通性测试' },
}

const themeOptions: { value: NotifyThemeStyle; label: string; swatch: string }[] = [
  { value: 'auto', label: '自动', swatch: 'linear-gradient(135deg,#10b981 0%,#f59e0b 52%,#ef4444 100%)' },
  { value: 'emerald', label: '翡翠绿', swatch: '#10b981' },
  { value: 'indigo', label: '靛青蓝', swatch: '#6366f1' },
  { value: 'slate', label: '商务灰', swatch: '#334155' },
  { value: 'amber', label: '暖琥珀', swatch: '#f59e0b' },
]

const scenarioOptionsByKind: Record<NotifyTemplateKind, { value: string; label: string }[]> = {
  sign: [
    { value: 'mixed', label: '部分异常' },
    { value: 'all_success', label: '全部成功' },
    { value: 'already_signed', label: '全部已签' },
    { value: 'all_failed', label: '全部失败' },
  ],
  alert: [
    { value: 'cookie_expired', label: '凭证失效' },
    { value: 'network_error', label: '上游超时' },
  ],
  test: [{ value: 'default', label: '标准示例' }],
}

const previewChannelOptions: SelectOption<PreviewChannel>[] = [
  { value: 'email', label: '邮箱 / PushPlus' },
  { value: 'feishu', label: '飞书卡片' },
  { value: 'dingtalk', label: '钉钉' },
  { value: 'wechat_work', label: '企业微信' },
  { value: 'wechat_mp', label: '微信公众号' },
]

const statusLabel = { success: '成功', already_signed: '已签到', failed: '失败' } as const

const router = inject(routerKey, null)
const loading = ref(true)
const loaded = ref(false)
const saving = ref(false)
const resetting = ref(false)
const previewLoading = ref(false)
const sendingTest = ref(false)
const showRawMarkdown = ref(false)
const copiedPreview = ref(false)
const emailViewport = ref<'desktop' | 'mobile'>('desktop')

const activeKind = ref<NotifyTemplateKind>('sign')
const activeScenario = ref<string>('mixed')
const previewChannel = ref<PreviewChannel>('email')
const focusedField = ref<string>('title')
let activeInputEl: HTMLInputElement | HTMLTextAreaElement | null = null

const drafts = ref<NotifyTemplateMap>({
  sign: {
    title: '', subtitle: '', header_text: '', footer_text: '', panel_url: '', theme_style: 'auto',
    show_summary: true, show_accounts: true, show_only_failed: false,
    show_platform: true, show_reward: true, show_balance: true,
    show_failure_reason: true, show_time: true, notify_only_on_failure: false,
    max_accounts: 20, wechat_show_real_names: false,
  },
  alert: {
    title: '', subtitle: '', header_text: '', suggestion: '', footer_text: '', panel_url: '', theme_style: 'auto',
    show_platform: true, show_error: true, show_balance: true, show_group: true,
    show_last_check: true, show_suggestion: true, show_time: true, wechat_show_real_names: false,
  },
  test: {
    title: '', subtitle: '', header_text: '', footer_text: '', panel_url: '', theme_style: 'auto',
    use_sample_sign_preview: true, show_channel_info: true, show_platform: true,
    show_reward: true, show_balance: true, show_time: true, wechat_show_real_names: false,
  },
})

const savedSnapshots = ref<Record<NotifyTemplateKind, string>>({ sign: '', alert: '', test: '' })
const customized = ref<Record<NotifyTemplateKind, boolean>>({ sign: false, alert: false, test: false })
const variables = ref<Record<NotifyTemplateKind, NotifyTemplateVariable[]>>({ sign: [], alert: [], test: [] })
const presets = ref<Record<NotifyTemplateKind, NotifyTemplatePreset[]>>({ sign: [], alert: [], test: [] })
const preview = ref<NotifyTemplatePreviewBundle | null>(null)
const channels = ref<NotifyChannel[]>([])
const testChannelId = ref<number | null>(null)

const currentOriginUrl = computed(() => {
  const origin = window.location?.origin || ''
  return /^https?:\/\//.test(origin) ? origin : ''
})

const activeDraft = computed<Record<string, any>>(() => drafts.value[activeKind.value])
const activeKindLabel = computed(() => kindMeta[activeKind.value].label)
const activeKindDesc = computed(() => kindMeta[activeKind.value].desc)
const currentVariables = computed(() => variables.value[activeKind.value] || [])
const currentPresets = computed(() => presets.value[activeKind.value] || [])
const currentScenarios = computed(() => scenarioOptionsByKind[activeKind.value] || [])

const dirtyMap = computed<Record<NotifyTemplateKind, boolean>>(() => ({
  sign: loaded.value && JSON.stringify(drafts.value.sign) !== savedSnapshots.value.sign,
  alert: loaded.value && JSON.stringify(drafts.value.alert) !== savedSnapshots.value.alert,
  test: loaded.value && JSON.stringify(drafts.value.test) !== savedSnapshots.value.test,
}))
const isDirty = computed(() => dirtyMap.value[activeKind.value])

const activePresetId = computed(() => {
  const draft = activeDraft.value
  for (const preset of currentPresets.value) {
    const matched = Object.entries(preset.patch).every(([k, v]) => draft[k] === v)
    if (matched) return preset.id
  }
  return ''
})

const enabledChannelOptions = computed<SelectOption<number>[]>(() =>
  channels.value
    .filter(c => c.is_enabled)
    .map(c => ({ value: c.id, label: `${c.name}（${getChannelTypeName(c.type)}）` }))
)

const activeMarkdown = computed(() => {
  if (!preview.value) return ''
  return previewChannel.value === 'wechat_work'
    ? preview.value.wechat_work_markdown
    : preview.value.dingtalk_markdown
})

function selectKind(val: NotifyTemplateKind) {
  activeKind.value = val
  focusedField.value = 'title'
  activeInputEl = null
  activeScenario.value = scenarioOptionsByKind[val][0]?.value || 'mixed'
}

function selectPreviewChannel(val: unknown) {
  if (val === 'email' || val === 'feishu' || val === 'dingtalk' || val === 'wechat_work' || val === 'wechat_mp') {
    previewChannel.value = val
  }
}

function trackFocus(field: string, event: FocusEvent) {
  focusedField.value = field
  const target = event.target
  if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) {
    activeInputEl = target
  }
}

function insertVariable(key: string) {
  const token = `{${key}}`
  const targetField = focusedField.value in activeDraft.value && typeof activeDraft.value[focusedField.value] === 'string'
    ? focusedField.value
    : 'title'
  const current = String(activeDraft.value[targetField] ?? '')

  if (activeInputEl && document.contains(activeInputEl)) {
    const start = activeInputEl.selectionStart ?? current.length
    const end = activeInputEl.selectionEnd ?? current.length
    const nextVal = current.slice(0, start) + token + current.slice(end)
    activeDraft.value[targetField] = nextVal
    const caretPos = start + token.length
    void nextTick(() => {
      activeInputEl?.focus()
      activeInputEl?.setSelectionRange?.(caretPos, caretPos)
    })
    return
  }

  activeDraft.value[targetField] = current ? `${current}${token}` : token
}

function applyPreset(preset: NotifyTemplatePreset) {
  Object.assign(activeDraft.value, preset.patch)
  window.$notify(`已套用「${preset.name}」，可继续微调后保存`, 'info')
}

function fillCurrentOrigin() {
  if (!currentOriginUrl.value) return
  activeDraft.value.panel_url = currentOriginUrl.value
}

function goToChannels() {
  void router?.push({ path: '/settings', query: { tab: 'notify' } })
}

let copyResetTimer: ReturnType<typeof setTimeout> | null = null
async function handleCopyPreview() {
  if (!preview.value) return
  let text = ''
  if (previewChannel.value === 'email') text = preview.value.html
  else if (previewChannel.value === 'feishu') text = JSON.stringify(preview.value.feishu_card, null, 2)
  else if (previewChannel.value === 'dingtalk') text = preview.value.dingtalk_markdown
  else if (previewChannel.value === 'wechat_work') text = preview.value.wechat_work_markdown
  else text = JSON.stringify(preview.value.wechat_mp, null, 2)

  try {
    await copyToClipboard(text)
    copiedPreview.value = true
    window.$notify('已复制当前渠道预览内容', 'success')
    if (copyResetTimer) clearTimeout(copyResetTimer)
    copyResetTimer = setTimeout(() => {
      copiedPreview.value = false
    }, 1800)
  } catch {
    window.$notify('复制失败，请手动复制', 'error')
  }
}

function mapPreviewChannelToBackend(ch: PreviewChannel): string {
  if (ch === 'email') return 'qq_email'
  if (ch === 'wechat_mp') return 'wechat_mp_managed'
  return ch
}

let previewTimer: ReturnType<typeof setTimeout> | null = null
let previewSeq = 0

async function refreshPreview() {
  if (!loaded.value) return
  const seq = ++previewSeq
  previewLoading.value = true
  try {
    const selectedChannel = channels.value.find(c => c.id === testChannelId.value)
    const response = await notifyTemplateApi.preview({
      kind: activeKind.value,
      channel_type: selectedChannel?.type || mapPreviewChannelToBackend(previewChannel.value),
      channel_name: selectedChannel?.name || '我的通知渠道',
      scenario: activeScenario.value,
      template: { ...activeDraft.value },
    })
    if (seq === previewSeq && response.success && response.data) {
      preview.value = response.data
    }
  } catch {
    // 草稿编辑过程中的瞬时校验失败不弹窗打断输入
  } finally {
    if (seq === previewSeq) previewLoading.value = false
  }
}

function schedulePreview() {
  if (!loaded.value) return
  if (previewTimer) clearTimeout(previewTimer)
  previewTimer = setTimeout(() => {
    void refreshPreview()
  }, 160)
}

watch(
  [activeKind, activeScenario, previewChannel, testChannelId, () => JSON.stringify(activeDraft.value)],
  () => {
    schedulePreview()
  }
)

function formatLarkMd(raw: string): string {
  let html = escapeHtml(raw)
  html = html.replace(/&lt;font color=['"]green['"]&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="lk-green">$1</span>')
  html = html.replace(/&lt;font color=['"]red['"]&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="lk-red">$1</span>')
  html = html.replace(/&lt;font color=['"]orange['"]&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="lk-orange">$1</span>')
  html = html.replace(/&lt;font color=['"]grey['"]&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="lk-grey">$1</span>')
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  html = html.replace(/`([^`]+)`/g, '<code class="lk-code">$1</code>')
  return html.replace(/\n/g, '<br>')
}

function formatBotMarkdown(raw: string): string {
  const lines = raw.split('\n')
  const out: string[] = []
  for (const line of lines) {
    let text = escapeHtml(line)
    text = text.replace(/&lt;font color=&quot;info&quot;&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="md-info">$1</span>')
    text = text.replace(/&lt;font color=&quot;warning&quot;&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="md-warn">$1</span>')
    text = text.replace(/&lt;font color=&quot;comment&quot;&gt;([\s\S]*?)&lt;\/font&gt;/g, '<span class="md-muted">$1</span>')
    text = text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    text = text.replace(/\*([^*]+)\*/g, '<em class="md-muted">$1</em>')
    text = text.replace(/`([^`]+)`/g, '<code class="lk-code">$1</code>')
    text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<span class="md-link">$1 ↗</span>')

    if (text.startsWith('#### ')) {
      out.push(`<div class="md-h4">${text.slice(5)}</div>`)
    } else if (text.startsWith('### ')) {
      out.push(`<div class="md-h3">${text.slice(4)}</div>`)
    } else if (text.trimStart().startsWith('&gt; ')) {
      const cleaned = text.trimStart().slice(5)
      out.push(`<div class="md-quote">${cleaned}</div>`)
    } else if (text.startsWith('- ')) {
      out.push(`<div class="md-li">${text.slice(2)}</div>`)
    } else if (!text.trim()) {
      out.push('<div class="md-gap"></div>')
    } else {
      out.push(`<div class="md-p">${text}</div>`)
    }
  }
  return out.join('')
}

async function loadAll() {
  loading.value = true
  try {
    const [tplRes, chRes] = await Promise.all([
      notifyTemplateApi.getAll(),
      notifyApi.getChannels().catch(() => ({ data: [] })),
    ])
    if (tplRes.success && tplRes.data) {
      drafts.value = {
        sign: { ...tplRes.data.templates.sign },
        alert: { ...tplRes.data.templates.alert },
        test: { ...tplRes.data.templates.test },
      }
      savedSnapshots.value = {
        sign: JSON.stringify(tplRes.data.templates.sign),
        alert: JSON.stringify(tplRes.data.templates.alert),
        test: JSON.stringify(tplRes.data.templates.test),
      }
      customized.value = { ...tplRes.data.customized }
      variables.value = tplRes.data.variables
      presets.value = tplRes.data.presets || { sign: [], alert: [], test: [] }
      loaded.value = true
    }
    const list: NotifyChannel[] = chRes.data || []
    channels.value = list
    const firstEnabled = list.find(c => c.is_enabled)
    if (firstEnabled) {
      testChannelId.value = firstEnabled.id
      if (firstEnabled.type === 'feishu') previewChannel.value = 'feishu'
      else if (firstEnabled.type === 'dingtalk') previewChannel.value = 'dingtalk'
      else if (firstEnabled.type === 'wechat_work') previewChannel.value = 'wechat_work'
      else if (firstEnabled.type === 'wechat_mp' || firstEnabled.type === 'wechat_mp_managed') previewChannel.value = 'wechat_mp'
      else previewChannel.value = 'email'
    }
    if (loaded.value) {
      await refreshPreview()
    }
  } catch (error) {
    window.$notify(apiError(error), 'error')
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  if (!loaded.value || saving.value) return
  saving.value = true
  const kind = activeKind.value
  try {
    const response = await notifyTemplateApi.update(kind, { ...drafts.value[kind] })
    if (!response.success || !response.data) throw new Error(response.message || '保存失败')
    drafts.value[kind] = { ...response.data } as any
    savedSnapshots.value[kind] = JSON.stringify(drafts.value[kind])
    customized.value[kind] = true
    window.$notify(response.message || '通知模板已保存', 'success')
    void refreshPreview()
  } catch (error) {
    window.$notify(apiError(error), 'error')
  } finally {
    saving.value = false
  }
}

async function handleReset() {
  if (!loaded.value || resetting.value) return
  resetting.value = true
  const kind = activeKind.value
  try {
    const response = await notifyTemplateApi.reset(kind)
    if (!response.success || !response.data) throw new Error(response.message || '恢复默认失败')
    drafts.value[kind] = { ...response.data } as any
    savedSnapshots.value[kind] = JSON.stringify(drafts.value[kind])
    customized.value[kind] = false
    window.$notify(response.message || '已恢复默认模板', 'success')
    void refreshPreview()
  } catch (error) {
    window.$notify(apiError(error), 'error')
  } finally {
    resetting.value = false
  }
}

async function handleTestSend() {
  if (!testChannelId.value || sendingTest.value) return
  sendingTest.value = true
  try {
    const response = await notifyTemplateApi.testSend({
      kind: activeKind.value,
      channel_id: testChannelId.value,
      scenario: activeScenario.value,
      template: { ...activeDraft.value },
    })
    if (!response.success) throw new Error(response.message || '发送失败')
    window.$notify(response.message || '示例通知已发送', 'success')
  } catch (error) {
    window.$notify(apiError(error), 'error')
  } finally {
    sendingTest.value = false
  }
}

onMounted(() => {
  void loadAll()
})

onUnmounted(() => {
  if (previewTimer) clearTimeout(previewTimer)
  if (copyResetTimer) clearTimeout(copyResetTimer)
})
</script>

<style scoped>
.head-left {
  display: flex;
  align-items: center;
  gap: var(--s2);
  flex-wrap: wrap;
}

.kind-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--s2) var(--s3);
}

.kind-tabs {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface-inset);
}

.kind-tab {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border: 0;
  border-radius: calc(var(--r-md) - 2px);
  background: transparent;
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  font-weight: 560;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.kind-tab:hover {
  color: var(--ink-max);
}

.kind-tab.is-active {
  background: var(--surface-raised);
  color: var(--signal-deep);
  font-weight: 650;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.kind-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
}

.kind-dot.is-dirty { background: var(--warn); }
.kind-dot.is-custom { background: var(--signal); }

.kind-desc {
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  white-space: nowrap;
}

.tpl-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(360px, 0.95fr);
  gap: var(--s4);
  align-items: start;
}

.tpl-editor {
  display: flex;
  flex-direction: column;
  gap: var(--s3);
  min-width: 0;
}

.editor-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--line-faint);
  border-radius: var(--r-lg);
  background: var(--surface-raised);
}

.editor-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.editor-card__title {
  color: var(--ink-max);
  font-size: var(--fn-md);
  font-weight: var(--weight-semibold);
  white-space: nowrap;
}

.editor-card__hint {
  color: var(--ink-faint);
  font-size: var(--fn-xs);
  white-space: nowrap;
}

/* 预设卡片 */
.preset-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(126px, 1fr));
  gap: 8px;
}

.preset-card {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--r-md);
  background: var(--surface-inset);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.preset-card:hover {
  border-color: var(--line-strong);
}

.preset-card.is-active {
  border-color: var(--signal);
  background: var(--signal-wash);
}

.preset-card__top {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--ink-max);
  font-size: var(--fn-xs);
  white-space: nowrap;
}

.preset-card.is-active .preset-card__top {
  color: var(--signal-deep);
}

.preset-card__desc {
  overflow: hidden;
  color: var(--ink-faint);
  font-size: 11px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 配色选择 */
.theme-picker {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  padding-top: 8px;
  border-top: 1px solid var(--line-faint);
}

.theme-picker__label {
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  font-weight: 560;
  white-space: nowrap;
}

.theme-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.theme-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border: 1px solid var(--line);
  border-radius: var(--r-full);
  background: var(--surface-inset);
  color: var(--ink);
  font-size: 11.5px;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.theme-pill.is-active {
  border-color: var(--signal);
  background: var(--signal-wash);
  color: var(--signal-deep);
  font-weight: 600;
}

.theme-swatch {
  width: 10px;
  height: 10px;
  border-radius: 999px;
  flex: none;
}

/* 变量芯片 */
.var-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.var-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-full);
  background: var(--surface-inset);
  color: var(--ink);
  font-size: 11px;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}

.var-chip code {
  font-family: var(--mono);
  color: var(--signal-deep);
  font-size: 11px;
}

.var-chip:hover {
  border-color: var(--signal);
  background: var(--signal-wash);
  color: var(--ink-max);
}

.field-stack {
  display: flex;
  flex-direction: column;
  gap: var(--s3);
}

.field-stack .form-item {
  margin-bottom: 0;
}

.label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 5px;
}

.label-row label {
  margin: 0;
  color: var(--ink);
  font-size: var(--fn-xs);
  font-weight: 560;
  white-space: nowrap;
}

.char-count {
  color: var(--ink-ghost);
  font-size: 11px;
  white-space: nowrap;
}

.inline-link-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--signal-deep);
  font-size: 11.5px;
  font-weight: 560;
  white-space: nowrap;
  cursor: pointer;
}

.inline-link-btn:hover {
  text-decoration: underline;
}

.form-row-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--s3);
}

.toggle-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
}

.toggle-cell {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  padding: 7px 10px;
  border: 1px solid var(--line-faint);
  border-radius: var(--r-md);
  background: var(--surface-inset);
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.toggle-cell:hover {
  border-color: var(--line);
}

.toggle-cell.is-dim {
  opacity: 0.5;
}

.toggle-label {
  overflow: hidden;
  color: var(--ink-max);
  font-size: var(--fn-xs);
  font-weight: 560;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.extra-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--line-faint);
}

.extra-row__inline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
}

.extra-row__item,
.extra-row__mini-switch {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--ink-muted);
  font-size: var(--fn-xs);
  white-space: nowrap;
}

.extra-row__mini-switch {
  cursor: pointer;
}

.extra-row__switch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px dashed var(--line);
  border-radius: var(--r-md);
  background: var(--surface-inset);
  cursor: pointer;
}

.extra-row__copy {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 2px 8px;
  min-width: 0;
}

.extra-row__copy strong {
  color: var(--ink-max);
  font-size: var(--fn-xs);
  font-weight: 600;
  white-space: nowrap;
}

.extra-row__copy span {
  color: var(--ink-faint);
  font-size: 11px;
  white-space: nowrap;
}

/* ── 右侧实时预览 */

.tpl-preview {
  position: sticky;
  top: calc(var(--site-header-height, 65px) + 12px);
  min-width: 0;
}

.preview-shell {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  background: var(--surface-raised);
  overflow: hidden;
}

.preview-toolbar {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-faint);
  background: var(--surface-inset);
}

.preview-toolbar__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.preview-toolbar__controls {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.preview-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ink-max);
  font-size: var(--fn-sm);
  font-weight: var(--weight-semibold);
  white-space: nowrap;
}

.preview-channel-select {
  width: 168px;
  max-width: 100%;
}

.scenario-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 8px;
}

.scenario-label {
  color: var(--ink-faint);
  font-size: 11.5px;
  white-space: nowrap;
}

.scenario-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.scenario-pill {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-full);
  background: var(--surface-raised);
  color: var(--ink-muted);
  font-size: 11px;
  white-space: nowrap;
  cursor: pointer;
  transition: all 0.14s ease;
}

.scenario-pill:hover {
  color: var(--ink-max);
}

.scenario-pill.is-active {
  border-color: var(--signal);
  background: var(--signal-wash);
  color: var(--signal-deep);
  font-weight: 600;
}

.test-send-bar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.test-channel-select {
  flex: 1;
  min-width: 0;
}

.no-channel-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border: 1px dashed var(--line);
  border-radius: var(--r-md);
  color: var(--ink-muted);
  font-size: 11.5px;
}

.preview-stage {
  padding: 14px;
  background: var(--surface-inset);
  transition: opacity 0.15s ease;
}

.preview-stage.is-updating {
  opacity: 0.72;
}

.preview-empty {
  padding: 40px 16px;
  text-align: center;
  color: var(--ink-muted);
  font-size: var(--fn-sm);
}

/* 邮件 HTML 预览 */
.preview-email-shell {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: #e2e8f0;
  overflow: hidden;
}

.email-top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  background: #ffffff;
  border-bottom: 1px solid #e2e8f0;
}

.email-subject {
  flex: 1;
  min-width: 0;
  color: #0f172a;
  font-size: 12.5px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.viewport-switch {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  border-radius: 6px;
  background: #f1f5f9;
  flex: none;
}

.vp-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 7px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #64748b;
  font-size: 11px;
  cursor: pointer;
}

.vp-btn.is-active {
  background: #ffffff;
  color: #0f172a;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.email-canvas {
  display: flex;
  justify-content: center;
  background: #f1f5f9;
}

.email-canvas.is-mobile {
  padding: 12px 0;
  background: #cbd5e1;
}

.email-iframe {
  width: 100%;
  height: 560px;
  border: 0;
  background: #f1f5f9;
  display: block;
  transition: width 0.2s ease;
}

.email-canvas.is-mobile .email-iframe {
  width: 375px;
  max-width: 100%;
  border-radius: 16px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.18);
}

/* 飞书卡片预览 */
.feishu-card {
  border: 1px solid #dee0e3;
  border-radius: 10px;
  background: #ffffff;
  color: #1f2329;
  overflow: hidden;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
}

.feishu-header {
  padding: 11px 14px;
  color: #ffffff;
  font-size: 14px;
  font-weight: 650;
  line-height: 1.4;
}

.feishu-header.tpl-green { background: #10b981; }
.feishu-header.tpl-orange { background: #f59e0b; }
.feishu-header.tpl-red { background: #ef4444; }
.feishu-header.tpl-blue { background: #3b82f6; }
.feishu-header.tpl-indigo { background: #6366f1; }
.feishu-header.tpl-wathet { background: #334155; }

.feishu-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 13px 14px;
  font-size: 13px;
  line-height: 1.6;
}

.feishu-hr {
  margin: 2px 0;
  border: 0;
  border-top: 1px solid #e5e7eb;
}

.feishu-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 12px;
}

.feishu-field.is-wide {
  grid-column: 1 / -1;
}

.feishu-actions {
  display: flex;
  gap: 8px;
}

.feishu-btn {
  display: inline-block;
  padding: 6px 14px;
  border-radius: 6px;
  background: #3370ff;
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
}

.feishu-note {
  color: #8f959e;
  font-size: 11.5px;
}

.feishu-body :deep(.lk-green) { color: #047857; }
.feishu-body :deep(.lk-red) { color: #dc2626; }
.feishu-body :deep(.lk-orange) { color: #d97706; }
.feishu-body :deep(.lk-grey) { color: #64748b; }
.feishu-body :deep(.lk-code),
.md-bubble :deep(.lk-code) {
  padding: 1px 5px;
  border-radius: 4px;
  background: #f1f5f9;
  color: #334155;
  font-family: var(--mono);
  font-size: 11.5px;
}

/* 钉钉 / 企业微信 Markdown 预览 */
.preview-md-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.md-mode-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.md-badge {
  color: var(--ink-muted);
  font-size: 11.5px;
  font-weight: 560;
}

.md-raw-toggle {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--r-sm);
  background: var(--surface-raised);
  color: var(--signal-deep);
  font-size: 11.5px;
  cursor: pointer;
}

.md-raw {
  margin: 0;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface-raised);
  color: var(--ink);
  font-family: var(--mono);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 480px;
  overflow: auto;
}

.md-bubble {
  padding: 14px 16px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #ffffff;
  color: #1e293b;
  font-size: 13px;
  line-height: 1.65;
  word-break: break-word;
}

.md-bubble :deep(.md-h3) { font-size: 15px; font-weight: 700; margin-bottom: 4px; color: #0f172a; }
.md-bubble :deep(.md-h4) { font-size: 13px; font-weight: 700; margin: 4px 0 2px; color: #334155; }
.md-bubble :deep(.md-quote) { padding: 2px 0 2px 10px; margin: 3px 0; border-left: 3px solid #cbd5e1; color: #475569; font-size: 12.5px; }
.md-bubble :deep(.md-li) { padding-left: 12px; position: relative; }
.md-bubble :deep(.md-li::before) { content: "•"; position: absolute; left: 2px; color: #94a3b8; }
.md-bubble :deep(.md-gap) { height: 6px; }
.md-bubble :deep(.md-info) { color: #047857; font-weight: 600; }
.md-bubble :deep(.md-warn) { color: #dc2626; font-weight: 600; }
.md-bubble :deep(.md-muted) { color: #64748b; font-size: 12px; }
.md-bubble :deep(.md-link) { color: #2563eb; text-decoration: underline; }

/* 微信公众号预览 */
.preview-wechat {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.wx-card {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  background: #ffffff;
  color: #111827;
  overflow: hidden;
}

.wx-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 14px;
  border-bottom: 1px solid #f3f4f6;
  font-size: 11.5px;
  color: #6b7280;
}

.wx-privacy-pill {
  padding: 1px 7px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-size: 10.5px;
  font-weight: 600;
}

.wx-privacy-pill.is-real {
  background: #ecfdf5;
  color: #047857;
}

.wx-card__title {
  padding: 10px 14px 4px;
  font-size: 14px;
  font-weight: 650;
}

.wx-kv {
  margin: 0;
  padding: 6px 14px 12px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 12.5px;
}

.wx-kv > div {
  display: flex;
  gap: 10px;
}

.wx-kv dt {
  width: 64px;
  flex: none;
  color: #6b7280;
}

.wx-kv dd {
  margin: 0;
  color: #111827;
  font-weight: 500;
}

.wx-card__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 14px;
  border-top: 1px solid #f3f4f6;
  color: #374151;
  font-size: 12.5px;
}

.wx-detail-label {
  color: var(--ink-muted);
  font-size: 11.5px;
  font-weight: 600;
}

.wx-detail-card {
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  color: #0f172a;
  overflow: hidden;
  font-size: 12.5px;
}

.wx-detail-bar { height: 4px; background: #10b981; }
.wx-detail-bar.lvl-warning { background: #f59e0b; }
.wx-detail-bar.lvl-danger { background: #ef4444; }
.wx-detail-bar.lvl-info { background: #3b82f6; }

.wx-detail-head {
  padding: 12px 14px 10px;
  border-bottom: 1px solid #f1f5f9;
}

.wx-detail-head h4 {
  margin: 0 0 3px;
  font-size: 14px;
  font-weight: 700;
}

.wx-detail-head p {
  margin: 0;
  color: #64748b;
  font-size: 11.5px;
}

.wx-detail-copy {
  margin: 0;
  padding: 10px 14px;
  border-bottom: 1px solid #f1f5f9;
  color: #334155;
  white-space: pre-wrap;
}

.wx-detail-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  background: #f8fafc;
  border-bottom: 1px solid #f1f5f9;
}

.wx-detail-metrics > div {
  padding: 8px 4px;
  text-align: center;
}

.wx-detail-metrics > div + div {
  border-left: 1px solid #e2e8f0;
}

.wx-detail-metrics dt { font-size: 11px; color: #64748b; }
.wx-detail-metrics dd { margin: 2px 0 0; font-size: 16px; font-weight: 700; font-variant-numeric: tabular-nums; }
.wx-detail-metrics dd.ok, .wx-acc-meta .ok { color: #047857; }
.wx-detail-metrics dd.bad { color: #dc2626; }

.wx-detail-reward {
  display: flex;
  justify-content: space-between;
  padding: 8px 14px;
  background: #ecfdf5;
  color: #047857;
  font-weight: 600;
  border-bottom: 1px solid #f1f5f9;
}

.wx-detail-facts,
.wx-detail-accounts {
  list-style: none;
  margin: 0;
  padding: 0;
}

.wx-detail-facts li {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 14px;
  border-bottom: 1px solid #f1f5f9;
}

.wx-detail-facts span { color: #64748b; }
.wx-detail-facts strong.danger { color: #dc2626; }
.wx-detail-facts strong.success { color: #047857; }

.wx-detail-accounts li {
  padding: 9px 14px;
  border-bottom: 1px solid #f1f5f9;
}

.wx-detail-accounts li:last-child { border-bottom: 0; }

.wx-acc-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.wx-acc-name {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}

.wx-chip {
  padding: 1px 6px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-size: 10.5px;
}

.wx-state {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: #f1f5f9;
  color: #475569;
}

.wx-state.success { background: #ecfdf5; color: #047857; }
.wx-state.failed { background: #fef2f2; color: #b91c1c; }

.wx-acc-meta {
  display: flex;
  gap: 10px;
  margin-top: 3px;
  color: #64748b;
  font-size: 11.5px;
}

.wx-acc-err {
  margin: 5px 0 0;
  padding: 5px 8px;
  border-radius: 6px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 11.5px;
}

.wx-detail-tip {
  margin: 10px 12px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  color: #92400e;
  font-size: 12px;
}

.wx-detail-tip strong {
  display: block;
  margin-bottom: 2px;
}

.wx-detail-foot {
  padding: 8px 14px;
  background: #f8fafc;
  border-top: 1px solid #f1f5f9;
  color: #94a3b8;
  font-size: 11px;
  text-align: center;
}

@media (max-width: 1120px) {
  .tpl-workspace {
    grid-template-columns: minmax(0, 1fr);
  }
  .tpl-preview {
    position: static;
  }
}

@media (max-width: 600px) {
  .form-row-2,
  .toggle-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .preview-toolbar__top,
  .test-send-bar,
  .no-channel-hint {
    flex-direction: column;
    align-items: stretch;
  }
  .preview-channel-select {
    width: 100%;
  }
}
</style>
