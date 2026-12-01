import { notifyManager } from '@tanstack/react-query';

// Radix (via the design-system Checkbox) needs ResizeObserver, which jsdom lacks (same stand-in as the product tests).
if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

// Node tests exercise relative eval API URLs with a browser-like origin.
if (!globalThis.location) {
  Object.defineProperty(globalThis, 'location', {
    configurable: true, value: new URL('http://localhost/'),
  });
}

// react-query defers notifications with setTimeout; flush them as microtasks so `await act(async () => {})` settles them.
notifyManager.setScheduler(callback => queueMicrotask(callback));
