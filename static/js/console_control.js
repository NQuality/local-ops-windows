'use strict';

export function consoleControlState(capabilities = {}, platform = {}) {
  const restartAvailable = capabilities.consoleControl !== false;
  // Older backends do not expose consoleStop.  Fall back to consoleControl so
  // an old Windows backend cannot accidentally render an enabled stop button.
  const stopAvailable = capabilities.consoleStop == null
    ? restartAvailable
    : capabilities.consoleStop !== false;
  const windows = platform.id === 'windows';
  return {
    restartAvailable,
    stopAvailable,
    launcherName: windows ? '总控台.exe' : '总控台.app',
  };
}

export function requestConsoleTabClose(windowLike, options = {}) {
  const schedule = options.setTimeout || globalThis.setTimeout;
  const onBlocked = options.onBlocked || (() => {});
  try {
    windowLike.close();
  } catch {
    // Treat browser policy errors exactly like a silent close refusal.
  }
  schedule(() => {
    let closed = false;
    try {
      closed = windowLike.closed === true;
    } catch {
      closed = false;
    }
    if (!closed) onBlocked();
  }, options.delayMs == null ? 250 : options.delayMs);
}
