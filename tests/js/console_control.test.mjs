import assert from 'node:assert/strict';
import test from 'node:test';

import {
  consoleControlState,
  requestConsoleTabClose,
} from '../../static/js/console_control.js';

test('Windows enables self-stop without enabling console restart', () => {
  assert.deepEqual(consoleControlState({
    consoleControl: false,
    consoleStop: true,
  }, { id: 'windows' }), {
    restartAvailable: false,
    stopAvailable: true,
    launcherName: '总控台.exe',
  });
});

test('old Windows capability sets keep both controls disabled', () => {
  assert.deepEqual(consoleControlState({
    consoleControl: false,
  }, { id: 'windows' }), {
    restartAvailable: false,
    stopAvailable: false,
    launcherName: '总控台.exe',
  });
});

test('macOS keeps restart and stop available', () => {
  assert.deepEqual(consoleControlState({
    consoleControl: true,
    consoleStop: true,
  }, { id: 'macos' }), {
    restartAvailable: true,
    stopAvailable: true,
    launcherName: '总控台.app',
  });
});

test('successful console exit requests a browser tab close', () => {
  let closeCalls = 0;
  let blocked = false;
  const tab = {
    closed: false,
    close() {
      closeCalls += 1;
      this.closed = true;
    },
  };
  requestConsoleTabClose(tab, {
    setTimeout(callback) { callback(); },
    onBlocked() { blocked = true; },
  });
  assert.equal(closeCalls, 1);
  assert.equal(blocked, false);
});

test('browser close refusal produces a clear fallback instead of a stale page', () => {
  let blocked = false;
  const tab = { closed: false, close() {} };
  requestConsoleTabClose(tab, {
    setTimeout(callback) { callback(); },
    onBlocked() { blocked = true; },
  });
  assert.equal(blocked, true);
});
