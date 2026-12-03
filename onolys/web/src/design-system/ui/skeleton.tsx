// Adapted from shadcn/ui (MIT). See THIRD_PARTY_NOTICES.md.
import { cn } from "../lib/cn";

/** Render a pulsing placeholder that takes the caller’s dimensions while content loads. */
function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      className={cn("animate-pulse rounded-md bg-accent", className)}
      {...props}
    />
  );
}

export { Skeleton };
