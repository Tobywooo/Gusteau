import type { ChatEvent, Message, Recipe, RecipeSummary, Session, Technique } from "./types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    // no-store: browsers remember permanent redirects, so one from a misconfigured server would otherwise stick after the fix.
    resp = await fetch(`/api${path}`, { ...init, cache: "no-store" });
  } catch {
    throw new ApiError("Can't reach the kitchen server. Check your connection, or reload the page to sign in again.", 0);
  }
  const body = await resp.json().catch(() => null);
  if (!resp.ok) throw new ApiError(body?.error ?? "The kitchen server had a problem. Try again.", resp.status);
  // An expired Cloudflare login answers with an HTML page instead of JSON.
  if (body === null) throw new ApiError("Your sign-in may have expired. Reload the page.", 401);
  return body as T;
}

const send = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export interface Filters {
  q: string;
  cuisine: string;
  course: string;
  max_minutes: string;
}

export interface Facets {
  cuisine: { value: string; count: number }[];
  course: { value: string; count: number }[];
}

export const api = {
  wake: () => request<{ speech?: boolean }>("/health").catch(() => undefined),
  transcribe: (wav: ArrayBuffer) =>
    request<{ text: string }>("/transcribe", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav, signal: AbortSignal.timeout(20_000) }),
  facets: () => request<Facets>("/facets"),
  search: (filters: Filters, skip = 0, signal?: AbortSignal) => {
    const params = new URLSearchParams({ skip: String(skip) });
    for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
    return request<RecipeSummary[]>(`/recipes?${params}`, { signal });
  },
  recipe: (id: string, scale = 1) => request<Recipe>(`/recipes/${id}?scale=${scale}`),
  technique: (slug: string) => request<Technique>(`/techniques/${encodeURIComponent(slug)}`),
  createSession: () => request<Session>("/sessions", send("POST", {})),
  session: (id: string) => request<Session>(`/sessions/${id}`),
  saveSession: (id: string, progress: Partial<Session>) => request<Session>(`/sessions/${id}`, send("PATCH", progress)),
  messages: (id: string) => request<Message[]>(`/sessions/${id}/messages`),
};

/** Splits a server-sent event stream into events, keeping any half-received event for the next chunk. */
export function parseEvents(buffer: string): { events: ChatEvent[]; rest: string } {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  const events = blocks
    .map((block) => block.trim())
    .filter((block) => block.startsWith("data:"))
    .map((block) => JSON.parse(block.slice(5)) as ChatEvent);
  return { events, rest };
}

export async function* chat(session: string, body: Record<string, unknown>, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  const resp = await fetch(`/api/sessions/${session}/chat`, { ...send("POST", body), signal });
  if (!resp.ok || !resp.body) {
    const problem = await resp.json().catch(() => null);
    throw new ApiError(problem?.error ?? "Gusteau can't answer right now.", resp.status);
  }
  const reader = resp.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    const parsed = parseEvents(buffer + value);
    buffer = parsed.rest;
    yield* parsed.events;
  }
}
