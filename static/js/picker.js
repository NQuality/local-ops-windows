'use strict';

export function pickerControlState(nativePicker, reason, options = {}) {
  const available = nativePicker !== false;
  const busy = !!options.busy;
  const detecting = !!options.detecting;
  return {
    cwdDisabled: !available || busy || detecting,
    scriptDisabled: !available || busy,
    reason: available ? '' : String(reason || '当前平台暂不支持此操作'),
  };
}

function shellQuotePath(path) {
  return "'" + String(path).replace(/'/g, "'\"'\"'") + "'";
}

export function fallbackScriptCommand(path) {
  const value = String(path);
  const windowsPath = /^[A-Za-z]:[\\/]/.test(value);
  const quoted = windowsPath ? '"' + value + '"' : shellQuotePath(value);
  const suffix = (value.match(/(\.[^./\\]+)$/) || [])[1]?.toLowerCase();
  if (windowsPath) {
    if (suffix === '.py') return 'python -- ' + quoted;
    if (suffix === '.ps1') {
      return 'powershell.exe -NoLogo -NoProfile -File ' + quoted;
    }
    return quoted;
  }
  if (suffix === '.py') return 'python3 -- ' + quoted;
  if (suffix === '.zsh') return '/bin/zsh -- ' + quoted;
  return '/bin/bash -- ' + quoted;
}

export function selectedPathParts(path) {
  const value = String(path);
  const index = Math.max(value.lastIndexOf('/'), value.lastIndexOf('\\'));
  return {
    dir: index > 0 ? value.slice(0, index) : '',
    base: index >= 0 ? value.slice(index + 1) : value,
  };
}

export async function applyWorkspacePickerResult(result, actions) {
  if (!result || result.ok === false || result.canceled || !result.path) {
    return false;
  }
  actions.setPath(result.path);
  actions.refresh();
  await actions.detect();
  return true;
}
