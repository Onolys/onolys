import type { ReactNode } from "react";
import { Badge } from "../ui/badge";

export type ToggleChipItem = { value: string; children: ReactNode; disabled?: boolean };
export type ToggleChipGroupProps = {
  label: string;
  items: readonly ToggleChipItem[];
  value: readonly string[];
  onValueChange: (value: string[]) => void;
};

/** Controlled option toggles. Each chip accepts custom display content. */
export function ToggleChipGroup({ label, items, value, onValueChange }: ToggleChipGroupProps) {
  return <div role="group" aria-label={label} className="ui-toggle-chip-group">
    {items.map(item => {
      const pressed = value.includes(item.value);
      return <Badge asChild variant="outline" key={item.value}>
        <button type="button" className="ui-toggle-chip" aria-pressed={pressed} disabled={item.disabled}
          onClick={() => onValueChange(pressed ? value.filter(v => v !== item.value) : [...value, item.value])}>
          {item.children}
        </button>
      </Badge>;
    })}
  </div>;
}
