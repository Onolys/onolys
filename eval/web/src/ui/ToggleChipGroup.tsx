import type { ReactNode } from "react";
import { Badge } from "@ds";

type ToggleChipItem<Value extends string> = { value: Value; children: ReactNode; disabled?: boolean };
type ToggleChipGroupProps<Value extends string> = {
  label: string;
  items: readonly ToggleChipItem<Value>[];
  value: readonly Value[];
  onValueChange: (value: Value[]) => void;
  /** Choose exactly one: a click selects that chip instead of toggling it. */
  single?: boolean;
};

/** Controlled option toggles (several, or exactly one with `single`). Each chip accepts custom display content. */
export function ToggleChipGroup<Value extends string>({ label, items, value, onValueChange, single }: ToggleChipGroupProps<Value>) {
  return <div role="group" aria-label={label} className="ui-toggle-chip-group">
    {items.map(item => {
      const pressed = value.includes(item.value);
      return <Badge asChild variant="outline" key={item.value}>
        <button type="button" className="ui-toggle-chip" aria-pressed={pressed} disabled={item.disabled}
          onClick={() => onValueChange(single ? [item.value] : pressed ? value.filter(v => v !== item.value) : [...value, item.value])}>
          {item.children}
        </button>
      </Badge>;
    })}
  </div>;
}
