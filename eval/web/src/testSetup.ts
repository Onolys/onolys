// Radix (via the design-system Checkbox) needs ResizeObserver, which jsdom lacks (same stand-in as the product tests).
if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}
