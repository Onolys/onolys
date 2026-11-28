import { describe, expect, it, vi } from "vitest";
import { renderBootError } from "@/app/bootError";

describe("renderBootError", () => {
  it("shows a fallback with a working reload button", () => {
    const root = document.createElement("div");
    const reload = vi.fn();
    renderBootError(root, reload);
    expect(root.textContent).toContain("Something went wrong");
    root.querySelector("button")!.click();
    expect(reload).toHaveBeenCalledOnce();
  });
});
