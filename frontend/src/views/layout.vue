<template>
  <div class="layout-shell">
    <!-- Top Navbar -->
    <header class="topbar">
      <!-- Brand -->
      <div class="topbar-brand" @click="$router.push('/dashboard')">
        <div class="brand-icon">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <polygon points="12 2 22 8.5 22 15.5 12 22 2 15.5 2 8.5 12 2" />
            <line x1="12" y1="22" x2="12" y2="15.5" />
            <polyline points="22 8.5 12 15.5 2 8.5" />
          </svg>
        </div>
        <span class="brand-text">智慧施工高危行为预警系统</span>
        <span class="brand-sub">SMART CONSTRUCTION RISK WARNING</span>
      </div>

      <!-- Nav -->
      <nav class="topbar-nav">
        <router-link to="/dashboard" class="nav-item" :class="{ active: $route.path === '/dashboard' }">
          系统首页
        </router-link>

        <el-dropdown trigger="hover" @command="onNavCmd">
          <span class="nav-item nav-dropdown" :class="{ active: $route.path.startsWith('/inference') }">
            场景图推理            <el-icon class="nav-caret"><ArrowDown /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="/inference/pipeline">
                <el-icon><Share /></el-icon>推理流水线              </el-dropdown-item>
              <el-dropdown-item command="/inference/video">
                <el-icon><VideoCamera /></el-icon>视频链路推理
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>

        <el-dropdown trigger="hover" @command="onNavCmd">
          <span class="nav-item nav-dropdown" :class="{ active: $route.path.startsWith('/rules') }">
            规则库管理
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="/rules/source">
                <el-icon><MagicStick /></el-icon>规则来源
              </el-dropdown-item>
              <el-dropdown-item command="/rules" divided>
                <el-icon><List /></el-icon>危险规则库
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>

        <el-dropdown trigger="hover" @command="onNavCmd">
          <span
            class="nav-item nav-dropdown"
            :class="{ active: $route.path.startsWith('/detection') || ['/model/training', '/model/compare'].includes($route.path) || $route.path === '/report' }"
          >
            资源管理
            <el-icon class="nav-caret"><ArrowDown /></el-icon>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="/detection/dataset">
                <el-icon><Picture /></el-icon>图像数据集              </el-dropdown-item>
              <el-dropdown-item command="/detection/task">
                <el-icon><DataLine /></el-icon>检测任务              </el-dropdown-item>
              <el-dropdown-item command="/detection/result">
                <el-icon><DataAnalysis /></el-icon>检测结果              </el-dropdown-item>
              <el-dropdown-item command="/report" divided>
                <el-icon><Document /></el-icon>评估报告
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <router-link to="/model/registry" class="nav-item"
          :class="{ active: $route.path.startsWith('/model/registry') }">
          模型注册
        </router-link>
      </nav>

      <!-- Right actions -->
      <div class="topbar-actions">
        <router-link to="/screen" class="header-screen" title="智慧监控大屏">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" width="16" height="16">
            <rect x="2" y="3" width="20" height="14" rx="1.5" />
            <line x1="8" y1="21" x2="16" y2="21" />
            <line x1="12" y1="17" x2="12" y2="21" />
          </svg>
          <span>监控大屏</span>
        </router-link>

        <div class="header-divider"></div>

        <span class="topbar-crumb">
          <span class="bc-item">系统首页</span>
          <template v-if="pageTitle !== '系统首页'">
            <span class="bc-sep">/</span>
            <span class="bc-current">{{ pageTitle }}</span>
          </template>
        </span>

        <div class="header-divider"></div>

        <el-dropdown trigger="click" @command="onUserCmd">
          <button class="user-btn">
            <div class="user-avatar">{{ userInitial }}</div>
            <span class="user-name">{{ userName }}</span>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="logout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <!-- Content -->
    <main class="content">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElIcon } from 'element-plus'
import { ArrowDown, DataAnalysis, DataLine, Document, List, MagicStick, Picture, Share, VideoCamera } from '@element-plus/icons-vue'
import { useUserStore } from '@/store/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const pageTitle = computed(() => route.meta?.title || '系统首页')
const userName = computed(() => userStore.userInfo?.realName || userStore.userInfo?.username || '用户')
const userInitial = computed(() => (userName.value || 'U')[0].toUpperCase())

function onNavCmd(path) {
  if (path) router.push(path)
}

function onUserCmd(cmd) {
  if (cmd === 'logout') {
    userStore.logout().then(() => router.push('/login'))
  }
}
</script>

<style scoped>
.layout-shell {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--color-bg);
}

/* 鈹€鈹€ Topbar 鈹€鈹€ */
.topbar {
  position: relative;
  height: var(--header-height);
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 0 26px;
  background: linear-gradient(180deg, #0a2741 0%, #071b2e 100%);
  border-bottom: 1px solid var(--tech-border-faint);
  flex-shrink: 0;
  box-shadow: 0 2px 12px rgba(0, 8, 16, 0.55);
}

.topbar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  color: #fff;
  padding-right: 8px;
  flex-shrink: 0;
}
.brand-icon {
  width: 34px; height: 34px;
  display: flex; align-items: center; justify-content: center;
  background: var(--color-primary);
  border-radius: var(--radius-lg);
  color: #fff;
  flex-shrink: 0;
}
.brand-icon svg { width: 21px; height: 21px; }
.brand-text {
  font-size: 1.05rem;
  font-weight: var(--font-bold);
  letter-spacing: 1.5px;
  white-space: nowrap;
  background: linear-gradient(90deg, #eaf8ff 30%, #49e6ff 100%);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
.brand-sub {
  font-size: 11px;
  letter-spacing: 2px;
  color: var(--tech-text-secondary);
  font-family: var(--font-mono);
  white-space: nowrap;
}

/* Cyan scan line under the whole topbar */
.topbar::after {
  content: '';
  position: absolute;
  left: 0; right: 0; bottom: -1px;
  height: 1px;
  background: linear-gradient(90deg, transparent 0%, rgba(25, 200, 255, 0.6) 18%, rgba(73, 230, 255, 0.9) 50%, rgba(25, 200, 255, 0.6) 82%, transparent 100%);
  box-shadow: 0 0 8px rgba(25, 200, 255, 0.5);
  pointer-events: none;
}

/* 鈹€鈹€ Nav 鈹€鈹€ */
.topbar-nav {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

/* el-dropdown wraps .nav-item in an extra element; prevent that wrapper
   (and everything else in the bar) from being squeezed. */
.topbar > *,
.topbar-nav > *,
.topbar-actions > * {
  flex-shrink: 0;
}
.topbar-nav .el-dropdown,
.topbar-actions .el-dropdown {
  display: inline-flex;
  align-items: center;
  height: 100%;
}

.nav-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 40px;
  padding: 0 20px;
  border-radius: var(--radius-md);
  text-decoration: none;
  color: var(--color-sidebar-text);
  font-size: 1rem;
  font-weight: var(--font-semibold);
  transition: all var(--transition-fast);
  cursor: pointer;
  white-space: nowrap;
  outline: none;
  flex-shrink: 0;
}
.nav-item:hover {
  background: var(--color-sidebar-hover);
  color: #eaf8ff;
}
.nav-item.active {
  background: var(--color-sidebar-active);
  color: var(--color-primary);
  position: relative;
}
.nav-item.active::after {
  content: '';
  position: absolute;
  left: 16px; right: 16px; bottom: 2px;
  height: 2px;
  background: linear-gradient(90deg, var(--cyan-500), var(--cyan-400));
  border-radius: 1px;
  box-shadow: 0 0 6px rgba(25, 200, 255, 0.6);
}
.nav-caret {
  font-size: 13px;
  opacity: 0.6;
}

/* 鈹€鈹€ Right actions 鈹€鈹€ */
.topbar-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  margin-left: auto;
}

.topbar-crumb {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.9rem;
  white-space: nowrap;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
}
@media (max-width: 1680px) {
  .brand-sub { display: none; }
}
@media (max-width: 1380px) {
  .topbar-crumb { display: none; }
}
@media (max-width: 1120px) {
  .topbar { gap: 12px; padding-inline: 14px; overflow-x: auto; }
  .nav-item { padding-inline: 12px; }
}
.bc-item { color: rgba(255, 255, 255, 0.35); }
.bc-sep { color: rgba(255, 255, 255, 0.25); margin: 0 2px; }
.bc-current { color: #eaf8ff; font-weight: var(--font-medium); }

.header-btn {
  width: 34px; height: 34px;
  display: flex; align-items: center; justify-content: center;
  border-radius: var(--radius-md);
  color: var(--color-text-secondary);
  background: transparent;
  border: none;
  cursor: pointer;
  transition: all var(--transition-fast);
  text-decoration: none;
}
.header-btn:hover { background: var(--color-slate-100); color: var(--color-text-primary); }

.header-screen {
  display: inline-flex; align-items: center; gap: 7px;
  height: 38px; padding: 0 16px;
  border-radius: var(--radius-md);
  color: #fff;
  background: linear-gradient(135deg, #f97316, #ea580c);
  border: none;
  font-size: 0.9rem; font-weight: var(--font-semibold);
  letter-spacing: .02em;
  cursor: pointer;
  text-decoration: none;
  box-shadow: 0 2px 8px rgba(249, 115, 22, .28);
  transition: all var(--transition-fast);
  white-space: nowrap;
}
.header-screen:hover { transform: translateY(-1px); box-shadow: 0 4px 14px rgba(249, 115, 22, .4); }
.header-screen svg { opacity: .95; }

.header-divider {
  width: 1px; height: 22px;
  background: rgba(255, 255, 255, 0.1);
  margin: 0 6px;
}

.user-btn {
  display: flex; align-items: center; gap: 8px;
  padding: 4px 10px 4px 4px;
  border-radius: var(--radius-lg);
  border: none;
  background: transparent;
  cursor: pointer;
  transition: background var(--transition-fast);
}
.user-btn:hover { background: var(--color-sidebar-hover); }

.user-avatar {
  width: 32px; height: 32px;
  border-radius: var(--radius-full);
  background: var(--color-primary);
  color: #fff;
  display: flex; align-items: center; justify-content: center;
  font-size: var(--text-sm);
  font-weight: var(--font-bold);
}
.user-name { font-size: 0.9rem; font-weight: var(--font-medium); color: #eaf8ff; }

/* 鈹€鈹€ Content 鈹€鈹€ */
.content {
  flex: 1;
  padding: 18px 22px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}
.content > * {
  width: 100%;
}
.content > * {
  flex: 1;
  min-height: 0;
}
/* login-page is not under .content; guard not needed */
</style>



