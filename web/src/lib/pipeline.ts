import { apiFetch, ApiError } from "@/lib/api";

export interface PipelineStage {
  id: string;
  name: string;
  position: number;
}

export interface Pipeline {
  id: string;
  name: string;
  is_default: boolean;
  position: number;

  created_at?: string | null;
  stages: PipelineStage[];
}

export interface StageInput {
  id?: string | null;
  name: string;
}

export interface PipelineUpdate {
  name?: string;
  is_default?: boolean;

  stages?: StageInput[];
}

export const pipelineApi = {

  list(signal?: AbortSignal): Promise<Pipeline[]> {
    return apiFetch<Pipeline[]>("/api/v1/pipelines", { signal });
  },

  create(body: {
    name: string;
    stages: string[];
    is_default?: boolean;
  }): Promise<Pipeline> {
    return apiFetch<Pipeline>("/api/v1/pipelines", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  update(id: string, body: PipelineUpdate): Promise<Pipeline> {
    return apiFetch<Pipeline>(`/api/v1/pipelines/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  },

  remove(id: string): Promise<{ deleted: boolean; id: string }> {
    return apiFetch<{ deleted: boolean; id: string }>(
      `/api/v1/pipelines/${id}`,
      { method: "DELETE" }
    );
  },

  duplicate(id: string): Promise<Pipeline> {
    return apiFetch<Pipeline>(`/api/v1/pipelines/${id}/duplicate`, {
      method: "POST",
    });
  },

  reorder(pipelineIds: string[]): Promise<Pipeline[]> {
    return apiFetch<Pipeline[]>("/api/v1/pipelines/reorder", {
      method: "POST",
      body: JSON.stringify({ pipeline_ids: pipelineIds }),
    });
  },
};

export function pipelineErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const idx = err.message.indexOf(": ");
    const body = idx >= 0 ? err.message.slice(idx + 2) : err.message;
    try {
      const parsed = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        return String((parsed as { detail: unknown }).detail);
      }
    } catch {

    }
    return body || err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong";
}
