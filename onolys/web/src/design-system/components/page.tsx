import type { ComponentProps } from "react";
import { cn } from "../lib/cn";

/** Supply aria-label or aria-labelledby when the section should be a named region. */
export function Section({ className, ...props }: ComponentProps<"section">) {
  return <section data-slot="section" className={cn("space-y-6", className)} {...props} />;
}
