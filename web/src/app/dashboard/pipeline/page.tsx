"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import {
  Plus,
  Target,
} from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Button, buttonVariants } from "@/components/ui/button";
import { FloatingPortal, useFloating } from "@/components/ui/floating";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { openPhone as openWith } from "@/lib/contact-phone";
import type { Activity, ActivityListResponse } from "@/lib/types";
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from "@/components/ui/select";
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch, cachedGet } from "@/lib/api";
import { toast } from "@/components/ui/sonner";
import { ContentState } from "@/components/ui/content-state";
import { usePageData, type PageLoadState } from "@/lib/use-page-data";
import {
  OpportunityCard,
  errorMessage,
  opportunityDisplayName,
} from "@/components/pipeline/opportunity-card";
import { SourceField } from "@/components/pipeline/source-field";
import { NewDealForm } from "@/components/pipeline/new-deal-form";
import { OpportunityPanel, type OppPanelTab } from "@/components/pipeline/opportunity-panel";
import type {
  Board,
  BoardStage,
  ContactSearchResult,
  Opportunity,
  OpportunityContact,
  PipelineStageSummary,
  PipelineSummary,
} from "@/components/pipeline/board-utils";
import {
  formatCurrency,
  loadOppSort,
  mapBoardOpp,
  OPP_SORTS,
  saveOppSort,
  sortOpps,
  STAGE_ACCENTS,
  type OppSort,
} from "@/components/pipeline/board-utils";
import { DataTableToolbar } from "@/components/ui/data-table-toolbar";
import { FilterPanel } from "@/components/ui/filter-panel";
import {
  EMPTY_QUERY,
  applyQuery,
  countConditions,
  type FilterFieldRegistry,
  type FilterQuery,
} from "@/lib/smart-list";
import Link from "next/link";
import { DollarSign } from "lucide-react";
import { useFeatureFlags } from "@/lib/use-feature-flags";

interface LostReason {
  id: string;
  name: string;
  position: number;
}

export default function OpportunitiesPage() {
  const router = useRouter();

  const { flagOn } = useFeatureFlags();

  const forecastOn = flagOn("opportunities.forecast");
  const lostReasonsOn = flagOn("opportunities.lost_reasons");

  const [lostReasons, setLostReasons] = useState<LostReason[]>([]);
  useEffect(() => {
    if (!lostReasonsOn) return;
    let cancelled = false;
    (async () => {
      try {
        const data = await apiFetch<LostReason[]>("/api/v1/lost-reasons");
        if (!cancelled) setLostReasons(data);
      } catch {
        if (!cancelled) setLostReasons([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [lostReasonsOn]);

  const [activeOpp, setActiveOpp] = useState<Opportunity | null>(null);

  const [activeOppTab, setActiveOppTab] = useState<OppPanelTab>("details");

  const openOpp = useCallback((opp: Opportunity, panelTab: OppPanelTab = "details") => {
    setActiveOppTab(panelTab);
    setActiveOpp(opp);
  }, []);

  const [pipelines, setPipelines] = useState<PipelineSummary[]>([]);
  const [selectedPipelineId, setSelectedPipelineId] = useState<string | null>(null);

  const [board, setBoard] = useState<Board | null>(null);

  const mutationEpochRef = useRef(0);
  const boardRefetchRef = useRef<(() => void) | null>(null);

  const [loadingPipelines, setLoadingPipelines] = useState(true);

  const [pipelinesFailed, setPipelinesFailed] = useState(false);
  const [pipelinesSeq, setPipelinesSeq] = useState(0);

  const [dragOverStage, setDragOverStage] = useState<string | null>(null);
  const [showNewDeal, setShowNewDeal] = useState(false);

  const [lostPrompt, setLostPrompt] = useState<{
    oppId: string;
    targetStageId: string;
    previousBoard: Board;
    optimisticBoard: Board;
  } | null>(null);
  const [lostReasonChoice, setLostReasonChoice] = useState<string>("");

  const [search, setSearch] = useState("");

  const [debouncedSearch, setDebouncedSearch] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);
  const [filterQuery, setFilterQuery] = useState<FilterQuery>(EMPTY_QUERY);

  const [oppSort, setOppSort] = useState<OppSort>(() => loadOppSort());
  const onOppSortChange = useCallback((next: OppSort) => {
    setOppSort(next);
    saveOppSort(next);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoadingPipelines(true);
      setPipelinesFailed(false);
      try {

        const data = await cachedGet<PipelineSummary[]>("/api/v1/pipelines");
        if (cancelled) return;
        setPipelines(data);
        if (data.length > 0) {

          const stored =
            typeof window !== "undefined"
              ? localStorage.getItem("opps_last_pipeline")
              : null;
          const remembered = stored && data.some((p) => p.id === stored) ? stored : null;
          const def = remembered ?? (data.find((p) => p.is_default) ?? data[0]).id;
          setSelectedPipelineId(def);
        }
      } catch (err) {
        if (!cancelled) {

          setPipelinesFailed(true);
          toast.error(errorMessage(err));
        }
      } finally {
        if (!cancelled) setLoadingPipelines(false);
      }
    })();
    return () => {
      cancelled = true;
    };

  }, [pipelinesSeq]);

  const boardLoad = usePageData<Board>({
    cacheKey: "pipeline#board",
    deps: [selectedPipelineId ?? ""],
    mutationEpochRef,
    refetchRef: boardRefetchRef,
    fetcher: async (signal) => {
      if (!selectedPipelineId) {

        return { pipeline: { id: "", name: "" }, stages: [] } as Board;
      }
      return apiFetch<Board>(`/api/v1/pipelines/${selectedPipelineId}/board`, {
        signal,
      });
    },
    isEmpty: (b) => !b.stages || b.stages.length === 0,
  });

  useEffect(() => {
    if (boardLoad.status !== "success") return;
    if ((boardLoad.fetchEpoch ?? 0) < mutationEpochRef.current) return;
    setBoard(boardLoad.data);
  }, [boardLoad]);

  const activeBoard: Board | null =
    board ?? (boardLoad.status === "success" ? boardLoad.data : null);

  const reconcileBoard = useCallback(() => {
    boardRefetchRef.current?.();
  }, []);

  useEffect(() => {
    if (selectedPipelineId && typeof window !== "undefined") {
      localStorage.setItem("opps_last_pipeline", selectedPipelineId);
    }
  }, [selectedPipelineId]);

  function handleDragStart(e: React.DragEvent, oppId: string) {
    e.dataTransfer.setData("text/plain", oppId);
    e.dataTransfer.effectAllowed = "move";
  }

  async function handleDrop(e: React.DragEvent, targetStageId: string) {
    e.preventDefault();
    setDragOverStage(null);
    const oppId = e.dataTransfer.getData("text/plain");
    if (!oppId || !activeBoard) return;

    const sourceStage = activeBoard.stages.find((s) =>
      s.opportunities.some((o) => o.id === oppId)
    );
    if (!sourceStage || sourceStage.id === targetStageId) return;
    const opp = sourceStage.opportunities.find((o) => o.id === oppId);
    if (!opp) return;

    const previous = activeBoard;
    const optimistic: Board = {
      ...activeBoard,
      stages: activeBoard.stages.map((s) => {
        if (s.id === sourceStage.id) {
          return { ...s, opportunities: s.opportunities.filter((o) => o.id !== oppId) };
        }
        if (s.id === targetStageId) {
          return { ...s, opportunities: [...s.opportunities, opp] };
        }
        return s;
      }),
    };
    setBoard(optimistic);

    mutationEpochRef.current += 1;

    const targetStage = activeBoard.stages.find((s) => s.id === targetStageId);
    const intoLost =
      lostReasonsOn &&
      (targetStage?.win_probability === 0 ||
        (targetStage?.name.trim().toLowerCase().includes("lost") ?? false));
    if (intoLost) {
      setLostReasonChoice(lostReasons[0]?.id ?? "");
      setLostPrompt({
        oppId,
        targetStageId,
        previousBoard: previous,
        optimisticBoard: optimistic,
      });
      return;
    }

    try {
      await apiFetch(`/api/v1/opportunities/${oppId}`, {
        method: "PATCH",
        body: JSON.stringify({ stage_id: targetStageId }),
      });

      reconcileBoard();
    } catch (err) {

      setBoard(previous);
      toast.error(`Move failed - ${errorMessage(err)}`);
    }
  }

  async function confirmLostMove() {
    if (!lostPrompt) return;
    const { oppId, targetStageId, previousBoard } = lostPrompt;
    if (!lostReasonChoice) {
      toast.error("Pick a lost reason");
      return;
    }
    setLostPrompt(null);
    try {
      await apiFetch(`/api/v1/opportunities/${oppId}`, {
        method: "PATCH",
        body: JSON.stringify({
          stage_id: targetStageId,
          status: "lost",
          lost_reason_id: lostReasonChoice,
        }),
      });

      reconcileBoard();
    } catch (err) {
      setBoard(previousBoard);
      toast.error(`Move failed - ${errorMessage(err)}`);
    }
  }

  function cancelLostMove() {
    if (lostPrompt) setBoard(lostPrompt.previousBoard);

    setLostPrompt(null);
  }

  async function handleDelete(oppId: string) {
    if (!window.confirm("Delete this opportunity?")) return;

    mutationEpochRef.current += 1;
    try {
      await apiFetch(`/api/v1/opportunities/${oppId}`, { method: "DELETE" });
      reconcileBoard();
    } catch (err) {
      toast.error(`Delete failed - ${errorMessage(err)}`);
    }
  }

  async function saveOppValue(oppId: string, nextValue: number | null) {
    const previous = board;
    if (previous) {
      setBoard(mapBoardOpp(previous, oppId, (o) => ({ ...o, value: nextValue })));
    }
    mutationEpochRef.current += 1;
    setActiveOpp((prev) => (prev && prev.id === oppId ? { ...prev, value: nextValue } : prev));
    try {
      await apiFetch(`/api/v1/opportunities/${oppId}`, {
        method: "PATCH",
        body: JSON.stringify({ value: nextValue }),
      });
      reconcileBoard();
    } catch (err) {
      if (previous) setBoard(previous);
      toast.error(`Save failed - ${errorMessage(err)}`);
    }
  }

  async function saveContactSource(oppId: string, contactId: string, nextSource: string) {
    const previous = board;
    if (previous) {
      setBoard(
        mapBoardOpp(previous, oppId, (o) =>
          o.contact ? { ...o, contact: { ...o.contact, source: nextSource || null } } : o
        )
      );
    }
    mutationEpochRef.current += 1;
    setActiveOpp((prev) =>
      prev && prev.id === oppId && prev.contact
        ? { ...prev, contact: { ...prev.contact, source: nextSource || null } }
        : prev
    );
    try {
      await apiFetch(`/api/v1/contacts/${contactId}`, {
        method: "PATCH",
        body: JSON.stringify({ source: nextSource || null }),
      });
      reconcileBoard();
    } catch (err) {
      if (previous) setBoard(previous);
      toast.error(`Save failed - ${errorMessage(err)}`);
    }
  }

  const selectedPipeline = pipelines.find((p) => p.id === selectedPipelineId) ?? null;

  const oppRegistry: FilterFieldRegistry = useMemo(
    () => [
      { key: "title", label: "Deal title", type: "string" },
      { key: "contact_name", label: "Contact", type: "string" },
      { key: "company", label: "Company", type: "string" },
      { key: "value", label: "Value", type: "number" },
      { key: "status", label: "Status", type: "string" },
    ],
    []
  );

  const filterCount = countConditions(filterQuery);

  const filteredBoard: Board | null = useMemo(() => {
    if (!activeBoard) return null;
    const q = debouncedSearch.toLowerCase();
    const matchSearch = (o: Opportunity) =>
      !q ||
      o.title.toLowerCase().includes(q) ||
      (o.contact?.full_name ?? "").toLowerCase().includes(q) ||
      (o.contact?.company ?? "").toLowerCase().includes(q);
    return {
      ...activeBoard,
      stages: activeBoard.stages.map((s) => {
        let opps = s.opportunities.filter(matchSearch);
        if (filterCount > 0) {
          const rows = opps.map((o) => ({
            title: o.title,
            contact_name: o.contact?.full_name ?? "",
            company: o.contact?.company ?? "",
            value: o.value ?? 0,
            status: o.status,
            __id: o.id,
          }));
          const keep = new Set(applyQuery(rows, filterQuery).map((r) => r.__id));
          opps = opps.filter((o) => keep.has(o.id));
        }

        return { ...s, opportunities: sortOpps(opps, oppSort) };
      }),
    };
  }, [activeBoard, debouncedSearch, filterQuery, filterCount, oppSort]);

  const { totalDeals, totalValue } = useMemo(() => {
    let deals = 0;
    let value = 0;
    for (const s of filteredBoard?.stages ?? []) {
      for (const o of s.opportunities) {
        deals += 1;
        value += o.value ?? 0;
      }
    }
    return { totalDeals: deals, totalValue: value };
  }, [filteredBoard]);

  const boardState: PageLoadState<Board> = !selectedPipelineId
    ? { status: "loading" }
    : boardLoad.status === "loading" && activeBoard
      ? { status: "success", data: activeBoard, retry: () => {} }
      : boardLoad;

  return (
    <>
      <PageHeader title="Opportunities" />

      <div className="flex min-h-0 flex-1 p-3 sm:p-5">
        <div
          data-testid="pipeline-workspace"
          className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-hidden rounded-xl border border-border bg-card p-3 sm:p-4 lg:p-5"
        >

      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground">
            {selectedPipeline?.name ?? "Opportunities"}
          </h2>
          {activeBoard && <p className="mt-1 text-sm text-muted-foreground">
            <span className="font-semibold text-foreground">{totalDeals.toLocaleString()}</span>{" "}
            opportunities
            {filterCount > 0 || search ? " (filtered)" : ""}
            {totalValue ? (
              <span className="ml-2 border-l border-border pl-2">
                {formatCurrency(totalValue)} open value
              </span>
            ) : null}

            {forecastOn &&
            activeBoard?.weighted_forecast_total !== null &&
            activeBoard?.weighted_forecast_total !== undefined ? (
              <span className="ml-2 inline-flex items-center gap-1.5 border-l border-border pl-2">
                {formatCurrency(activeBoard.weighted_forecast_total)} weighted forecast


              </span>
            ) : null}
          </p>}
        </div>
      </div>

      <DataTableToolbar
        className="max-sm:[&>div>div:last-child]:w-full max-sm:[&>div>div:last-child]:ml-0"
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Search deals, contacts, companies…"
        filterContent={
          <FilterPanel registry={oppRegistry} query={filterQuery} onChange={setFilterQuery} />
        }
        filterCount={filterCount}
        onClearFilters={() => setFilterQuery(EMPTY_QUERY)}
        leading={
          pipelines.length > 0 && selectedPipelineId ? (
            <div className="w-full sm:w-56">
              <Select
                value={selectedPipelineId}
                onValueChange={(v) => {
                  setSelectedPipelineId(v);
                  setShowNewDeal(false);
                }}
              >
                <SelectTrigger aria-label="Select pipeline" className="h-11 bg-card">
                  <SelectValue placeholder="Select pipeline" />
                </SelectTrigger>
                <SelectContent>
                  {pipelines.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : undefined
        }
        trailing={
          selectedPipeline ? (
            <div className="flex w-full min-w-0 max-w-full flex-wrap items-center gap-2 sm:w-auto">

              <div className="min-w-[160px] flex-1 sm:w-44 sm:flex-none">
                <Select
                  value={oppSort}
                  onValueChange={(v) => onOppSortChange(v as OppSort)}
                >
                  <SelectTrigger aria-label="Sort opportunities" className="h-11 bg-card">
                    <SelectValue placeholder="Sort" />
                  </SelectTrigger>
                  <SelectContent>
                    {OPP_SORTS.map((s) => (
                      <SelectItem key={s.value} value={s.value}>
                        {s.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <Link
                href="/dashboard/settings/opportunities-pipelines"
                data-testid="board-pipelines-settings-link"
                className={cn(buttonVariants({ variant: "secondary" }), "shrink-0")}
              >
                Pipeline settings
              </Link>
              <Dialog open={showNewDeal} onOpenChange={setShowNewDeal}>
              <DialogTrigger asChild>
                <Button className="shrink-0">
                  <Plus className="size-4" /> Add opportunity
                </Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader>
                  <DialogTitle>New opportunity</DialogTitle>
                  <DialogDescription>Add a deal to {selectedPipeline.name}.</DialogDescription>
                </DialogHeader>
                <NewDealForm
                  pipeline={selectedPipeline}
                  onCreated={() => {
                    setShowNewDeal(false);

                    mutationEpochRef.current += 1;
                    reconcileBoard();
                  }}
                  onCancel={() => setShowNewDeal(false)}
                />
              </DialogContent>
            </Dialog>
            </div>
          ) : undefined
        }
      />

      {loadingPipelines ? (
        <BoardSkeleton />
      ) : pipelinesFailed && pipelines.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-destructive/30 bg-destructive/5 py-20 text-center">
          <p className="text-lg font-medium text-foreground">Couldn&apos;t load pipelines.</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Check your connection and try again.
          </p>
          <Button size="sm" variant="outline" className="mt-3" onClick={() => setPipelinesSeq((n) => n + 1)}>
            Retry
          </Button>
        </div>
      ) : pipelines.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border py-20 text-center">
          <p className="text-lg font-medium text-foreground">No pipeline yet</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Create a pipeline in Settings to start tracking opportunities.
          </p>
        </div>
      ) : (

        <ContentState
          className="flex min-h-0 flex-1 flex-col"
          state={boardState}
          variant="card"
          empty={{ icon: <Target className="size-5" />, title: "No deals in this pipeline yet" }}
        >
          {() => filteredBoard ? (

        <div className="flex min-h-0 flex-1 gap-4 overflow-auto pb-2">
          {filteredBoard.stages.map((stage, stageIdx) => {
            const sum = stage.opportunities.reduce((acc, o) => acc + (o.value ?? 0), 0);
            const accent = STAGE_ACCENTS[stageIdx % STAGE_ACCENTS.length];
            return (
              <div
                key={stage.id}
                onDragOver={(e) => {
                  e.preventDefault();

                  setDragOverStage((prev) => (prev === stage.id ? prev : stage.id));
                }}
                onDragLeave={() => setDragOverStage(null)}
                onDrop={(e) => handleDrop(e, stage.id)}
                className={cn(

                  "flex min-w-[19rem] max-w-[19rem] flex-shrink-0 flex-col overflow-visible rounded-xl border border-border bg-muted/40 transition-colors",
                  dragOverStage === stage.id && "ring-2 ring-primary"
                )}
              >
                <div className="flex items-center justify-between px-3.5 py-3">
                  <div className="flex items-center gap-2">
                    <span className={cn("size-2 rounded-full", accent)} />
                    <span className="text-sm font-semibold text-foreground">{stage.name}</span>
                    <span className="rounded-full bg-card px-1.5 py-0.5 text-xs font-semibold text-muted-foreground ring-1 ring-border/60">
                      {stage.opportunities.length}
                    </span>

                    {forecastOn &&
                      stage.win_probability !== null &&
                      stage.win_probability !== undefined && (
                        <span
                          title="Default win probability for this stage"
                          className="rounded-full bg-primary/10 px-1.5 py-0.5 text-xs font-semibold text-primary ring-1 ring-primary/20"
                        >
                          {stage.win_probability}%
                        </span>
                      )}
                  </div>
                  {sum > 0 && (
                    <span className="text-xs font-semibold text-foreground">
                      {formatCurrency(sum)}
                    </span>
                  )}
                </div>

                {forecastOn &&
                  stage.weighted_forecast !== null &&
                  stage.weighted_forecast !== undefined &&
                  stage.weighted_forecast > 0 && (
                    <div className="flex items-center justify-between px-3 pb-1.5 text-xs text-muted-foreground">
                      <span>Weighted forecast</span>
                      <span className="font-semibold text-foreground">
                        {formatCurrency(stage.weighted_forecast)}
                      </span>
                    </div>
                  )}

                <div className="flex flex-1 flex-col gap-2.5 px-2.5 pb-3.5">
                  {stage.opportunities.length === 0 ? (
                    <div className="m-1 rounded-xl border border-dashed border-border/70 bg-card/60 px-2 py-8 text-center text-xs text-muted-foreground">
                      {search || filterCount > 0 ? "No matches" : "No deals"}
                    </div>
                  ) : (
                    stage.opportunities.map((opp) => (

                      <div
                        key={opp.id}
                        className="group/oppcard relative z-0 hover:z-30"
                      >
                        <OpportunityCard
                          opp={opp}
                          draggable
                          onDragStart={(e) => handleDragStart(e, opp.id)}
                          onOpenPanel={() => openOpp(opp)}
                          onOpenContact={(contactId) =>
                            router.push(`/dashboard/contacts/${contactId}`)
                          }
                          onCall={(target) => void openWith(target)}
                        />

                        <button
                          type="button"
                          aria-label="Delete opportunity"
                          title="Delete opportunity"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleDelete(opp.id);
                          }}
                          className="absolute -right-1.5 -top-1.5 z-10 hidden rounded-full border border-border bg-card p-1 text-muted-foreground hover:bg-muted hover:text-destructive group-hover/oppcard:block"
                        >
                          <X className="size-3" />
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
        </ContentState>
      )}
        </div>
      </div>

      <OpportunityPanel
        opp={activeOpp}
        initialTab={activeOppTab}
        onClose={() => setActiveOpp(null)}
        onOpenRecord={(contactId) => router.push(`/dashboard/contacts/${contactId}`)}
        onCall={(target) => void openWith(target)}
        onSaveValue={saveOppValue}
        onSaveSource={saveContactSource}
      />

      <Dialog
        open={lostPrompt !== null}
        onOpenChange={(o) => {
          if (!o) cancelLostMove();
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              Why was this deal lost?


            </DialogTitle>
          </DialogHeader>
          {lostReasons.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No lost reasons configured yet. Add reasons in Settings →
              Opportunities &amp; Pipelines.
            </p>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="lost-reason">Lost reason</Label>
              <Select value={lostReasonChoice} onValueChange={setLostReasonChoice}>
                <SelectTrigger id="lost-reason" className="h-11 bg-card">
                  <SelectValue placeholder="Select a reason" />
                </SelectTrigger>
                <SelectContent>
                  {lostReasons.map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {r.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={cancelLostMove}>
              Cancel
            </Button>
            <Button
              type="button"
              onClick={() => void confirmLostMove()}
              disabled={lostReasons.length === 0 || !lostReasonChoice}
            >
              Mark lost
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function BoardSkeleton() {
  return (
    <div className="flex gap-4 overflow-x-hidden pb-4">
      {[...Array(4)].map((_, i) => (
        <div key={i} className="flex min-w-72 flex-shrink-0 flex-col rounded-xl border border-border bg-muted/40">
          <div className="px-3.5 py-3">
            <div className="h-4 w-24 animate-pulse rounded bg-muted" />
          </div>
          <div className="flex flex-col gap-2.5 px-2.5 pb-3.5">
            {[...Array(3)].map((_, j) => (
              <div key={j} className="h-20 animate-pulse rounded-xl bg-card" />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
