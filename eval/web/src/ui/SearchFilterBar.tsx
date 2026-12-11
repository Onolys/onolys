import { Check, ChevronDown, Filter, Search } from 'lucide-react';
import { useId, useState } from 'react';
import { DropdownMenu as DropdownMenuPrimitive } from 'radix-ui';
import { Button, DropdownMenu, DropdownMenuContent, DropdownMenuTrigger, Input } from '@ds';
import './ui.css';

/** One multi-select filter: the options to offer and the values currently chosen. An empty selection means no filtering. */
export type FilterSpec = { key: string; label: string; options: readonly string[]; selected: readonly string[]; onChange: (selected: string[]) => void };

/** A compact dropdown of checkable options that stays open while several are toggled. */
function MultiSelectFilter({ label, options, selected, onChange }: Omit<FilterSpec, 'key'>) {
  return <DropdownMenu>
    <DropdownMenuTrigger className="h-8 min-h-8 min-w-8 gap-1 rounded-md border border-border bg-background px-2 text-xs hover:bg-accent">
      <span>{label}{selected.length ? ` ${selected.length}` : ''}</span><ChevronDown aria-hidden="true" className="size-3" />
    </DropdownMenuTrigger>
    <DropdownMenuContent align="start" className="max-h-72">
      {options.length === 0 ? <p className="px-2 py-1 text-xs text-muted-foreground">No options</p> : options.map(option =>
        <DropdownMenuPrimitive.CheckboxItem key={option} checked={selected.includes(option)} onSelect={event => event.preventDefault()}
          onCheckedChange={checked => onChange(checked ? [...selected, option] : selected.filter(value => value !== option))}
          className="relative flex min-h-8 cursor-default items-center gap-2 rounded-sm py-1 pr-2 pl-7 text-xs outline-none select-none focus:bg-accent focus:text-accent-foreground">
          <DropdownMenuPrimitive.ItemIndicator className="absolute left-2 inline-flex"><Check aria-hidden="true" className="size-3" /></DropdownMenuPrimitive.ItemIndicator>
          {option}
        </DropdownMenuPrimitive.CheckboxItem>)}
    </DropdownMenuContent>
  </DropdownMenu>;
}

/** A search field with a search button and a filter button beside it. The search runs on Enter or the search button, and the filter button shows or hides a row of multi-select filters (closed by default). */
export function SearchFilterBar({ label, placeholder, query, onSearch, filters }: {
  /** Accessible name of the search field (it has no visible label). */
  label: string; placeholder?: string;
  /** The search currently applied; the field's typed text stays a draft until a search runs. */
  query: string; onSearch: (query: string) => void; filters: readonly FilterSpec[];
}) {
  const [draft, setDraft] = useState(query);
  const [open, setOpen] = useState(false);
  const filtersId = useId();
  return <div className="ui-search-bar">
    <div className="ui-search-row">
      <Input type="search" aria-label={label} value={draft} placeholder={placeholder} className="h-8 min-h-8 text-sm"
        onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') onSearch(draft); }} />
      <Button type="button" variant="outline" aria-label="Search" className="h-8 min-h-8 w-8 min-w-8" onClick={() => onSearch(draft)}><Search aria-hidden="true" /></Button>
      <Button type="button" variant="outline" aria-label="Filters" aria-expanded={open} aria-controls={filtersId} className="h-8 min-h-8 w-8 min-w-8" onClick={() => setOpen(previous => !previous)}><Filter aria-hidden="true" /></Button>
    </div>
    {open && <div id={filtersId} role="group" aria-label="Filters" className="ui-filter-row">
      {filters.map(({ key, ...filter }) => <MultiSelectFilter key={key} {...filter} />)}
    </div>}
  </div>;
}
