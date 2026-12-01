import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState, type ComponentProps } from "react";
import { Button } from "../ui/button";

/** Copies a selectable value and announces the result. `status` keeps the action label and shows a message beside it. */
export function CopyButton({
  value,
  label = "Copy",
  feedback = "brief",
  showIcon = true,
  failureMessage = "Could not copy. Select the text to copy it manually.",
  size = "sm",
  disabled,
}: {
  value: string;
  label?: string;
  feedback?: "brief" | "persistent" | "status";
  showIcon?: boolean;
  failureMessage?: string;
} & Pick<ComponentProps<typeof Button>, "size" | "disabled">) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const attempt = useRef(0);

  useEffect(() => () => {
    attempt.current++;
    clearTimeout(timer.current);
  }, []);

  async function copy() {
    const current = ++attempt.current;
    clearTimeout(timer.current);
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      if (current === attempt.current) setState("failed");
      return;
    }
    if (current !== attempt.current) return;
    setState("copied");
    if (feedback === "brief") timer.current = setTimeout(() => setState("idle"), 1500);
  }

  const copied = state === "copied";
  const showCopiedLabel = copied && feedback !== "status";
  const showStatus = state === "failed" || (copied && feedback === "status");
  const successMessage = feedback === "brief" ? "Copied to clipboard" : "Copied.";
  return (
    <>
      <span role="status" className={showStatus ? "max-w-full wrap-anywhere text-sm text-muted-foreground" : "sr-only"}>
        {copied ? successMessage : state === "failed" ? failureMessage : ""}
      </span>
      <Button type="button" variant="outline" size={size} disabled={disabled} onClick={() => void copy()}>
        {showIcon && (showCopiedLabel ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />)}
        {showCopiedLabel ? "Copied" : label}
      </Button>
    </>
  );
}
