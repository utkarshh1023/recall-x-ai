import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Empty, Failure, Loading, Marked, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, place, SOURCES } from "@/lib/text";
import type { SearchResult } from "@/lib/types";

const MODES = { hybrid: "Best match", semantic: "By meaning", keyword: "Exact words" };
interface Response { query: string; took_ms: number; confident: boolean; results: SearchResult[] }

export default function Search() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "", mode = params.get("mode") ?? "hybrid", type = params.get("type") ?? "", category = params.get("category") ?? "", since = params.get("since") ?? "";
  const [text, setText] = useState(q);
  const cache = useQueryClient();
  const set = (key: string, value: string) => setParams((p) => { value ? p.set(key, value) : p.delete(key); return p; });
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api.get<string[]>("/documents/categories") });
  const history = useQuery({ queryKey: ["search-history"], queryFn: () => api.get<{ query: string; result_count: number }[]>("/search/history") });
  const found = useQuery({
    queryKey: ["search", q, mode, type, category, since], enabled: !!q,
    queryFn: async () => {
      const r = await api.post<Response>("/search", { query: q, mode, source_types: type ? [type] : [], categories: category ? [category] : [], since: since ? new Date(since).toISOString() : null, limit: 20 });
      cache.invalidateQueries({ queryKey: ["search-history"] });
      return r;
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); set("q", text.trim()); };
  const select = "field w-auto py-1.5";
  return (
    <Page title="Search" intro="Finds passages by meaning and by exact words. You can write “last week” or “in March” in the query.">
      <form onSubmit={submit} className="flex gap-2"><input type="search" autoFocus aria-label="Search" className="field py-3 text-lg" value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="database connection limit" /><Button type="submit" variant="primary" className="px-6">Search</Button></form>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <select aria-label="Match" className={select} value={mode} onChange={(e) => set("mode", e.target.value)}>{Object.entries(MODES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Type" className={select} value={type} onChange={(e) => set("type", e.target.value)}><option value="">Any type</option>{Object.entries(SOURCES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Category" className={select} value={category} onChange={(e) => set("category", e.target.value)}><option value="">Any category</option>{categories.data?.map((c) => <option key={c}>{c}</option>)}</select>
        <label className="flex items-center gap-2 text-soft">Added since<input type="date" className={select} value={since} onChange={(e) => set("since", e.target.value)} /></label>
      </div>
      <div className="mt-8">
        <Failure error={found.error} />
        {!q && (history.data?.length ? <><h2 className="mb-3 text-lg">Recent searches</h2><ul className="space-y-1">{history.data.map((h) => <li key={h.query}><button type="button" className="hover:text-action" onClick={() => { setText(h.query); set("q", h.query); }}>{h.query}</button> <span className="text-soft">{h.result_count} found</span></li>)}</ul></>
          : <Empty title="Search inside everything you saved">Try a question or a phrase you remember. Results are passages, with the page or minute they come from.</Empty>)}
        {q && found.isPending && <Loading label="Searching" />}
        {found.data && <>
          <p className="mb-5 text-soft">{found.data.results.length} {found.data.results.length === 1 ? "passage" : "passages"} in {Math.round(found.data.took_ms)} ms{!found.data.confident && found.data.results.length > 0 && ". Nothing matches closely; these are the nearest."}</p>
          {!found.data.results.length && <Empty title="Nothing found">Try fewer or different words, or remove a filter.</Empty>}
          <ol className="space-y-7">{found.data.results.map((r) => (
            <li key={r.chunk_id} className="grid gap-x-8 gap-y-2 md:grid-cols-[1fr_10rem]">
              <div className="min-w-0"><h2 className="text-lg"><Link to={`/app/library/${r.document_id}#${r.chunk_id}`} className="hover:text-action">{r.title}</Link></h2>
                <p className="mb-1.5 text-sm text-soft">{[SOURCES[r.source_type], place(r), r.category, ago(r.created_at)].filter(Boolean).join(", ")}</p>
                <p className="line-clamp-4 max-w-[75ch] break-words"><Marked text={r.text} query={q} /></p></div>
              <dl className="space-y-1.5 text-sm text-soft">{([["Meaning", r.scores.semantic], ["Words", r.scores.keyword > 0 ? 1 - 1 / (1 + r.scores.keyword) : 0], ...(mode === "hybrid" ? [["Relevance", 1 / (1 + Math.exp(-(r.scores.rerank + 3) / 2))]] : [])] as [string, number][]).map(([label, v]) => (
                <div key={label} className="grid grid-cols-[4.5rem_1fr] items-center gap-2"><dt>{label}</dt><dd className="h-1.5 rounded bg-raised" title={v.toFixed(2)}><span className="block h-full rounded bg-[#338ced]" style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%` }} /><span className="sr-only">{v.toFixed(2)}</span></dd></div>))}</dl>
            </li>))}</ol></>}
      </div>
    </Page>
  );
}
