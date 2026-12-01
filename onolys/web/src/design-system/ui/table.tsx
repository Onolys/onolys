// Adapted from shadcn/ui (MIT). See THIRD_PARTY_NOTICES.md.
import * as React from "react";
import { cn } from "../lib/cn";

/** Native table markup with explicit roles for the stacked layout. */
function Table({ className, ...props }: React.ComponentProps<"table">) {
  return <table data-slot="table" role="table" className={cn("ui-table w-full caption-bottom text-sm", className)} {...props} />;
}

function TableHeader({ className, ...props }: React.ComponentProps<"thead">) {
  return (
    // eslint-disable-next-line jsx-a11y/no-redundant-roles -- The stacked layout can change the native display role.
    <thead
      data-slot="table-header"
      role="rowgroup"
      className={cn("[&_tr]:border-b", className)}
      {...props}
    />
  );
}

function TableBody({ className, ...props }: React.ComponentProps<"tbody">) {
  return (
    // eslint-disable-next-line jsx-a11y/no-redundant-roles -- A stacked tbody uses display: block.
    <tbody
      data-slot="table-body"
      role="rowgroup"
      className={cn("[&_tr:last-child]:border-0", className)}
      {...props}
    />
  );
}

function TableRow({ className, ...props }: React.ComponentProps<"tr">) {
  return (
    <tr
      data-slot="table-row"
      role="row"
      className={cn(
        "border-b border-border transition-colors hover:bg-muted has-aria-expanded:bg-muted data-[state=selected]:bg-selected",
        className,
      )}
      {...props}
    />
  );
}

function TableHead({ className, scope = "col", ...props }: React.ComponentProps<"th">) {
  return (
    <th
      data-slot="table-head"
      scope={scope}
      role={scope === "row" || scope === "rowgroup" ? "rowheader" : "columnheader"}
      className={cn(
        "h-10 px-2 text-left align-middle font-medium whitespace-normal wrap-anywhere text-foreground",
        className,
      )}
      {...props}
    />
  );
}

/** The mobile label is visual. Use the native column header for accessible names. */
function TableCell({ className, children, label, ...props }: React.ComponentProps<"td"> & { label?: string }) {
  return (
    // eslint-disable-next-line jsx-a11y/no-interactive-element-to-noninteractive-role -- Restore the cell role when CSS makes it a grid.
    <td data-slot="table-cell" data-label={label} role="cell" className={cn("p-2 align-middle whitespace-normal wrap-anywhere", className)} {...props}>
      {label ? (
        <>
          <span className="ui-table-cell-label" data-label={label} aria-hidden="true" />
          <div className="min-w-0">{children}</div>
        </>
      ) : children}
    </td>
  );
}

export {
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
};
