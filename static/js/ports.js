'use strict';
/* ============================================================
   ports.js — 端口归一化纯函数（无 DOM 依赖）

   配置端口用于启动前校验，ports 才是运行中进程实际监听的端口。
   两者不一致时，所有“打开/复制”动作必须使用实际端口，避免给出失效链接。
   独立成模块供启动台 / 服务监控 / 命令面板复用，也可被 node 直接单测。
   ============================================================ */

export function normalizePort(value) {
  const port = Number(value);
  return Number.isInteger(port) && port > 0 && port <= 65535 ? port : null;
}

export function configuredPort(app) {
  return normalizePort(app && app.port);
}

export function actualPorts(app) {
  const seen = new Set();
  for (const value of (app && Array.isArray(app.ports) ? app.ports : [])) {
    const port = normalizePort(value);
    if (port) seen.add(port);
  }
  return [...seen];
}

export function hasPortMismatch(app) {
  const configured = configuredPort(app);
  const actual = actualPorts(app);
  return !!(app && app.running && configured && app.listening === false
    && actual.length && !actual.includes(configured));
}

/*
 * WSL 的 localhost 转发由 Windows 的 wslrelay.exe 持有监听套接字，而非
 * controller Job 内的 wsl.exe。因此它不能被提升为“受管 PID”，也绝不能
 * 借此开放 stop/kill；这里只放行已经过 controller 身份校验的服务的本机
 * 打开动作。条件保持窄，避免把普通端口占用误当作可访问的服务。
 */
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1']);
const WSL_COMMAND_RE = /\bwsl(?:\.exe)?\b/i;

export function isWslForwardedPort(app) {
  const owner = app && app.portOwner;
  return !!(
    app
    && (app.kind || 'service') === 'service'
    && app.running
    && configuredPort(app)
    && app.listening === false
    && app.portOccupied === true
    && !app.portConflict
    && owner
    && owner.currentUser === true
    && !owner.appId
    && String(owner.name || '').toLowerCase() === 'wslrelay.exe'
    && LOOPBACK_HOSTS.has(String(owner.openHost || '').toLowerCase())
    && WSL_COMMAND_RE.test(String(app.command || ''))
  );
}

/*
 * 端口需要用户处理的统一口径。受管 WSL 服务的 localhost 转发虽然由
 * wslrelay.exe 占用端口，但它不是冲突；仅可用于显示和打开，绝不改变
 * 后端对受管进程身份或 stop/kill 权限的判断。
 */
export function portNeedsAttention(app) {
  return !!(app && (app.portConflict ||
    (app.portOccupied && !isWslForwardedPort(app))));
}

export function preferredOpenPort(app) {
  const configured = configuredPort(app);
  const actual = actualPorts(app);
  if (hasPortMismatch(app)) return actual[0] || null;
  if (configured && (!app || !app.running || app.listening !== false)) return configured;
  return actual[0] || configured;
}

export function displayedPorts(app) {
  const configured = configuredPort(app);
  const actual = actualPorts(app);
  if (app && app.running && actual.length) {
    const preferred = preferredOpenPort(app);
    return [preferred, ...actual.filter(port => port !== preferred)];
  }
  return configured ? [configured] : actual;
}

export function portIsOpenable(app) {
  if (app && app.compose && app.compose.status !== 'ready') return false;
  const wslForwarded = isWslForwardedPort(app);
  return !!(app && app.running && preferredOpenPort(app)
    && (!configuredPort(app) || app.listening !== false || hasPortMismatch(app)
      || wslForwarded));
}

export function localServiceUrl(item, port) {
  const value = normalizePort(port);
  if (!value) return '';
  let host = item && item.openHosts && item.openHosts[String(value)];
  if (!host && item) host = item.openHost;
  if (host !== 'localhost') {
    try {
      const parsed = new URL('http://' + host);
      const ipv4 = /^\d+\.\d+\.\d+\.\d+$/.test(parsed.hostname);
      const ipv6 = /^\[[0-9a-f:]+\]$/i.test(parsed.hostname);
      host = (ipv4 || ipv6) && parsed.host === parsed.hostname
        && parsed.pathname === '/' && !parsed.username && !parsed.password
        && !parsed.search && !parsed.hash ? parsed.hostname : '127.0.0.1';
    } catch (_error) { host = '127.0.0.1'; }
  }
  return 'http://' + host + ':' + value;
}
