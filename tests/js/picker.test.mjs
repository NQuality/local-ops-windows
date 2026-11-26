import assert from 'node:assert/strict';
import test from 'node:test';

import {
  applyWorkspacePickerResult,
  fallbackScriptCommand,
  pickerControlState,
  selectedPathParts,
} from '../../static/js/picker.js';

test('nativePicker capability controls both buttons with the real reason', () => {
  assert.deepEqual(pickerControlState(true, ''), {
    cwdDisabled: false,
    scriptDisabled: false,
    reason: '',
  });
  assert.deepEqual(pickerControlState(false, 'COM 自检失败'), {
    cwdDisabled: true,
    scriptDisabled: true,
    reason: 'COM 自检失败',
  });
  assert.equal(
    pickerControlState(true, '', { detecting: true }).cwdDisabled,
    true,
  );
});

test('Windows Unicode path is split and quoted for the generated command', () => {
  const path = 'C:\\项目 空间\\脚本 café.py';
  assert.deepEqual(selectedPathParts(path), {
    dir: 'C:\\项目 空间',
    base: '脚本 café.py',
  });
  assert.equal(fallbackScriptCommand(path), 'python -- "' + path + '"');
});

test('workspace selection stores the full path then triggers detection', async () => {
  const calls = [];
  const applied = await applyWorkspacePickerResult(
    { ok: true, path: 'C:\\工作 区\\项目' },
    {
      setPath(path) { calls.push(['path', path]); },
      refresh() { calls.push(['refresh']); },
      async detect() { calls.push(['detect']); },
    },
  );
  assert.equal(applied, true);
  assert.deepEqual(calls, [
    ['path', 'C:\\工作 区\\项目'],
    ['refresh'],
    ['detect'],
  ]);
});

test('cancel does not change the form or trigger project detection', async () => {
  let called = false;
  const actions = {
    setPath() { called = true; },
    refresh() { called = true; },
    async detect() { called = true; },
  };
  assert.equal(await applyWorkspacePickerResult(
    { ok: false, canceled: true }, actions), false);
  assert.equal(called, false);
});
