import { ChevronDown, Filter, Search } from 'lucide-react';
import { useId, useState } from 'react';
import { Button } from '../ui/button';
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuTrigger } from '../ui/dropdown-menu';
import { Input } from '../ui/input';

/** One multi-select filter: the options to offer and the values currently chosen. An empty selection means no filtering. */
export type FilterSpec = { key: string; label: string; options: readonly string[]; selected: readonly string[]; formatOption?: (value: string) => string; onChange: (selected: string[]) => void };

/** A compact dropdown of checkable options that stays open while several are toggled. */
function MultiSelectFilter({ label, options, selected, formatOption, onChange }: Omit<FilterSpec, 'key'>) {
  return <DropdownMenu>
    <DropdownMenuTrigger className="h-8 min-h-8 min-w-8 gap-1 rounded-md border border-border bg-background px-2 text-xs hover:bg-accent">
      <span>{label}{selected.length ? ` ${selected.length}` : ''}</span><ChevronDown aria-hidden="true" className="size-3" />
    </DropdownMenuTrigger>
    <DropdownMenuContent align="start" className="max-h-72">
      {options.length === 0 ? <p className="px-2 py-1 text-xs text-muted-foreground">No options</p> : options.map(option =>
        <DropdownMenuCheckboxItem key={option} checked={selected.includes(option)} onSelect={event => event.preventDefault()}
          onCheckedChange={checked => onChange(checked ? [...selected, option] : selected.filter(value => value !== option))}
          className="min-h-8 py-1 pl-7 text-xs">{formatOption?.(option) ?? option}</DropdownMenuCheckboxItem>)}
    </DropdownMenuContent>
  </DropdownMenu>;
}

/** Render a live search field or a submitted search with optional collapsed multi-select filters. */
export function SearchFilterBar({ label, placeholder, query, onSearch, filters = [], mode = 'submit' }: {
  /** Accessible name of the search field (it has no visible label). */
  label: string; placeholder?: string;
  /** The search currently applied; submitted search keeps typed text as a draft. */
  query: string; onSearch: (query: string) => void; filters?: readonly FilterSpec[]; mode?: 'live' | 'submit';
}) {
  const [draft, setDraft] = useState({ query, text: query });
  const [open, setOpen] = useState(false);
  const filtersId = useId();
  const submits = mode === 'submit';
  if (submits && draft.query !== query) setDraft({ query, text: query });
  const value = submits && query === draft.query ? draft.text : query;
  const hasFilters = filters.length > 0;
  const SearchRow = submits || hasFilters ? 'div' : 'label';
  return <div className="ui-search-bar">
    <SearchRow className={submits ? 'ui-search-row' : 'ui-table-search'}>
      {!submits && <Search aria-hidden="true" />}
      <Input type="search" aria-label={label} value={value} placeholder={placeholder} className={submits ? 'h-8 min-h-8 text-sm' : undefined}
        onChange={event => {
          const next = event.target.value;
          if (submits) setDraft({ query, text: next });
          if (!submits || next === '') onSearch(next);
        }} onKeyDown={submits ? event => { if (event.key === 'Enter') { event.preventDefault(); onSearch(value); } } : undefined} />
      {submits && <Button type="button" variant="outline" aria-label="Search" className="h-8 min-h-8 w-8 min-w-8" onClick={() => onSearch(value)}><Search aria-hidden="true" /></Button>}
      {hasFilters && <Button type="button" variant="outline" aria-label="Filters" aria-expanded={open} aria-controls={filtersId} className="h-8 min-h-8 w-8 min-w-8" onClick={() => setOpen(previous => !previous)}><Filter aria-hidden="true" /></Button>}
    </SearchRow>
    {hasFilters && open && <div id={filtersId} role="group" aria-label="Filters" className="ui-filter-row">
      {filters.map(({ key, ...filter }) => <MultiSelectFilter key={key} {...filter} />)}
    </div>}
  </div>;
}
