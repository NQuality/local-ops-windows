'use strict';

import { configuredPort, portIsOpenable, preferredOpenPort } from './ports.js';

/*
 * 浏览器只允许在用户点击的同步调用栈里可靠地创建新标签页。因此先预留
 * about:blank，等后端状态确认服务真正监听后再跳转，避免弹窗拦截和过早
 * 打开 ERR_CONNECTION_REFUSED 页面。
 */
export const START_OPEN_DELAYS_MS = [0, 400, 800, 1400, 2200, 3200, 4500];

export function shouldReserveStartTab(app) {
  return !!(app && (app.kind || 'service') === 'service' && configuredPort(app));
}

export function readyStartedServicePort(app) {
  if (!app || (app.kind || 'service') !== 'service' || !portIsOpenable(app)) {
    return null;
  }
  return preferredOpenPort(app);
}

export function reserveStartTab(app, openTab) {
  const required = shouldReserveStartTab(app);
  if (!required) return { required: false, blocked: false, tab: null };
  let tab = null;
  try {
    tab = openTab('about:blank', '_blank');
  } catch (_error) {
    tab = null;
  }
  if (!tab) return { required: true, blocked: true, tab: null };
  try {
    const doc = tab.document;
    doc.title = '正在启动服务…';
    doc.body.textContent = '服务正在启动，端口就绪后将自动打开…';
    doc.body.style.cssText = [
      'margin:0', 'min-height:100vh', 'display:grid', 'place-items:center',
      'background:#0b111b', 'color:#dce7f5',
      'font:15px system-ui,-apple-system,"Segoe UI",sans-serif',
    ].join(';');
  } catch (_error) {
    /* about:blank 的提示渲染失败不影响稍后导航。 */
  }
  try { tab.opener = null; } catch (_error) { /* best effort */ }
  return { required: true, blocked: false, tab };
}

export async function waitForStartedService(id, options) {
  const delays = options.delays || START_OPEN_DELAYS_MS;
  const sleep = options.sleep || (ms => new Promise(resolve => setTimeout(resolve, ms)));
  for (const delay of delays) {
    if (delay > 0) await sleep(delay);
    await options.poll();
    const app = options.findApp(id);
    if (readyStartedServicePort(app)) return app;
  }
  return null;
}

export function navigateReservedStartTab(reservation, app, buildUrl) {
  const port = readyStartedServicePort(app);
  if (!reservation || !reservation.tab || reservation.tab.closed || !port) return '';
  const url = buildUrl(app, port);
  if (!url) return '';
  try {
    if (reservation.tab.location
        && typeof reservation.tab.location.replace === 'function') {
      reservation.tab.location.replace(url);
    } else {
      reservation.tab.location.href = url;
    }
    return url;
  } catch (_error) {
    return '';
  }
}

export function closeReservedStartTab(reservation) {
  if (!reservation || !reservation.tab || reservation.tab.closed) return;
  try { reservation.tab.close(); } catch (_error) { /* best effort */ }
}
