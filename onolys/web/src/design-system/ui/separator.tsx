// Adapted from shadcn/ui (MIT). See THIRD_PARTY_NOTICES.md.
"use client";

import * as React from "react";
import { cn } from "../lib/cn";
import { Separator as SeparatorPrimitive } from "radix-ui";

/** Draw a horizontal or vertical rule and hide it from assistive technology by default. */
function Separator({
  className,
  orientation = "horizontal",
  decorative = true,
  ...props
}: React.ComponentProps<typeof SeparatorPrimitive.Root>) {
  return (
    <SeparatorPrimitive.Root
      data-slot="separator"
      decorative={decorative}
      orientation={orientation}
      className={cn(
        "shrink-0 bg-border data-[orientation=horizontal]:h-px data-[orientation=horizontal]:w-full data-[orientation=vertical]:h-full data-[orientation=vertical]:w-px",
        className,
      )}
      {...props}
    />
  );
}

export { Separator };
