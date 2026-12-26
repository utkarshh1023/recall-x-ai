export interface User { id: string; email: string; name: string; role: string; created_at: string }
export interface Doc {
  id: string; title: string; file_name: string; source_type: string; source_ref: string; size_bytes: number; status: string;
  error: string; language: string; category: string; category_confidence: number; category_source: string; tags: string[];
  keywords: string[]; meta: Record<string, unknown>; embedding_version: string; created_at: string; stage: string | null;
  progress: number | null; duplicate: boolean; excerpt: string;
}
export interface Chunk { id: string; position: number; text: string; heading: string; page: number | null; start_seconds: number | null; injection_flag: boolean }
export interface Source {
  number: number; kind: "document" | "memory"; document_id: string | null; chunk_id: string | null; memory_id: string | null;
  title: string; heading: string; page: number | null; start_seconds: number | null; source_type: string; score: number;
  flagged: boolean; snippet: string; evidence?: string[];
}
export interface Validation { cited: number[]; removed: number[]; unsupported: { claim: string; citations: number[] }[]; uncited: number; claims: number }
export interface Message {
  id: string; role: "user" | "assistant"; content: string; citations: Source[]; created_at: string;
  meta: { mode?: string; notice?: string; validation?: Validation; answered?: boolean; total_ms?: number; closest?: { document_id: string; title: string }[] };
}
export type ChatEvent =
  | { type: "start"; conversation_id: string } | { type: "status"; text: string }
  | { type: "sources"; sources: Source[]; notice: string } | { type: "delta"; text: string }
  | { type: "done"; message: Message } | { type: "error"; message: string };
export interface Conversation { id: string; title: string; updated_at: string }
export interface Memory {
  id: string; kind: string; content: string; project: string; status: "active" | "suggested" | "outdated"; confidence: number;
  origin: string; superseded_by: string | null; updated_at: string; sources: { document_id: string; title: string; quote: string }[];
  links: { id: string; content: string; similarity: number }[]; duplicates: string[];
}
export interface GraphNode { id: string; name: string; kind: string; aliases: string[]; mentions: number; documents: number; distance: number | null }
export interface GraphEdge { id: string; source: string; target: string; predicate: string; method: string; confidence: number; evidence: string; document_id: string; weight: number }
export interface SearchResult {
  chunk_id: string; document_id: string; title: string; heading: string; page: number | null; start_seconds: number | null; source_type: string;
  category: string; created_at: string; text: string; flagged: boolean; scores: { semantic: number; keyword: number; rerank: number };
}
