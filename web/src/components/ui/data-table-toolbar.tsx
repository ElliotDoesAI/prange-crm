"use client"

import * as React from "react"
import { ListFilter, Search, X } from "lucide-react"

import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PillBadge } from "@/components/ui/pill-badge"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"

interface DataTableToolbarProps {

  search?: string
  onSearchChange?: (value: string) => void
  searchPlaceholder?: string

  filterContent?: React.ReactNode

  filterCount?: number
  onClearFilters?: () => void

  leading?: React.ReactNode

  trailing?: React.ReactNode

  belowBar?: React.ReactNode

  selectedCount?: number
  onClearSelection?: () => void
  bulkActions?: React.ReactNode

  className?: string
}

export function DataTableToolbar({
  search,
  onSearchChange,
  searchPlaceholder = "Search…",
  filterContent,
  filterCount = 0,
  onClearFilters,
  leading,
  trailing,
  belowBar,
  selectedCount = 0,
  onClearSelection,
  bulkActions,
  className,
}: DataTableToolbarProps) {
  const [filterOpen, setFilterOpen] = React.useState(false)
  const hasSelection = selectedCount > 0

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {hasSelection ? (

        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-primary/30 bg-primary/[0.04] px-3 py-2">
          <PillBadge tone="primary">{selectedCount} selected</PillBadge>
          <div className="flex flex-wrap items-center gap-1.5">{bulkActions}</div>
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto"
            onClick={onClearSelection}
          >
            <X className="size-3.5" /> Clear
          </Button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          {leading}
          {onSearchChange && (
            <div className="relative max-w-sm flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                className="pl-8"
                placeholder={searchPlaceholder}
                value={search ?? ""}
                onChange={(e) => onSearchChange(e.target.value)}
              />
            </div>
          )}

          {filterContent && (
            <Popover open={filterOpen} onOpenChange={setFilterOpen}>
              <PopoverTrigger>
                <Button variant="outline" size="default" type="button">
                  <ListFilter className="size-4" />
                  Filters
                  {filterCount > 0 && (
                    <PillBadge tone="primary" size="sm" className="ml-0.5">
                      {filterCount}
                    </PillBadge>
                  )}
                </Button>
              </PopoverTrigger>
              <PopoverContent
                align="end"
                className="w-[34rem] max-w-[calc(100vw-2rem)] p-3"
              >
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-sm font-semibold text-foreground">Filters</span>
                  {filterCount > 0 && onClearFilters && (
                    <button
                      type="button"
                      onClick={onClearFilters}
                      className="text-xs text-muted-foreground hover:text-destructive"
                    >
                      Clear all
                    </button>
                  )}
                </div>
                {filterContent}
              </PopoverContent>
            </Popover>
          )}

          {trailing && <div className="ml-auto flex items-center gap-2">{trailing}</div>}
        </div>
      )}
      {belowBar}
    </div>
  )
}
