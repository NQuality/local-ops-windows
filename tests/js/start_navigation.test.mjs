import assert from 'node:assert/strict';
import test from 'node:test';

import {
  closeReservedStartTab,
  navigateReservedStartTab,
  readyStartedServicePort,
  reserveStartTab,
  shouldReserveStartTab,
  waitForStartedService,
} from '../../static/js/start_navigation.js';

test('only a configured service reserves a tab on user start', () => {
  assert.equal(shouldReserveStartTab({ kind: 'service', port: 8890 }), true);
  assert.equal(shouldReserveStartTab({ kind: 'task', port: 8890 }), false);
  assert.equal(shouldReserveStartTab({ kind: 'service', port: null }), false);
});

test('tab is reserved synchronously and detached from its opener', () => {
  let call = null;
  const tab = {
    opener: {}, closed: false,
    document: { title: '', body: { textContent: '', style: { cssText: '' } } },
  };
  const reservation = reserveStartTab(
    { kind: 'service', port: 8890 },
    (...args) => { call = args; return tab; },
  );
  assert.deepEqual(call, ['about:blank', '_blank']);
  assert.equal(reservation.blocked, false);
  assert.equal(tab.opener, null);
  assert.match(tab.document.body.textContent, /端口就绪后将自动打开/);
});

test('blocked popup is reported without affecting service start', () => {
  const reservation = reserveStartTab(
    { kind: 'service', port: 8890 }, () => null);
  assert.deepEqual(reservation, { required: true, blocked: true, tab: null });
});

test('waits until the started service is actually openable', async () => {
  const states = [
    { kind: 'service', running: false, port: 8890, listening: false, ports: [] },
    { kind: 'service', running: true, port: 8890, listening: false, ports: [] },
    { kind: 'service', running: true, port: 8890, listening: true, ports: [8890] },
  ];
  let index = -1;
  const sleeps = [];
  const result = await waitForStartedService('app1', {
    delays: [0, 10, 20],
    async poll() { index += 1; },
    findApp() { return states[index]; },
    async sleep(ms) { sleeps.push(ms); },
  });
  assert.equal(result, states[2]);
  assert.deepEqual(sleeps, [10, 20]);
});

test('navigates to the verified actual port and closes an unused tab', () => {
  let opened = '';
  let closed = false;
  const reservation = {
    required: true,
    blocked: false,
    tab: {
      closed: false,
      location: { replace(url) { opened = url; } },
      close() { closed = true; },
    },
  };
  const app = {
    kind: 'service', running: true, port: 8890,
    listening: false, ports: [8891],
  };
  assert.equal(readyStartedServicePort(app), 8891);
  assert.equal(navigateReservedStartTab(
    reservation, app, (_item, port) => 'http://127.0.0.1:' + port),
  'http://127.0.0.1:8891');
  assert.equal(opened, 'http://127.0.0.1:8891');
  closeReservedStartTab(reservation);
  assert.equal(closed, true);
});

test('recognizes a verified WSL relay as an openable started service', () => {
  const app = {
    kind: 'service', running: true, port: 8768, listening: false,
    ports: [], portOccupied: true,
    command: '"C:\\Windows\\System32\\wsl.exe" -d Ubuntu -- bash app.sh',
    portOwner: {
      name: 'wslrelay.exe', currentUser: true, openHost: '127.0.0.1', appId: null,
    },
  };
  assert.equal(readyStartedServicePort(app), 8768);
});
