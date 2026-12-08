import { apiFetch } from "@/lib/api";

export interface Snippet {
  id: string;
  title: string;
  body: string;
  updated_at?: string | null;
}

export interface SnippetDraft {
  id?: string;
  title: string;
  body: string;
}

export const snippetsApi = {

  list: (signal?: AbortSignal) =>
    apiFetch<Snippet[]>("/api/v1/conversations/snippets", { signal }),

  replace: (snippets: SnippetDraft[]) =>
    apiFetch<Snippet[]>("/api/v1/conversations/snippets", {
      method: "PUT",
      body: JSON.stringify(snippets),
    }),
};
