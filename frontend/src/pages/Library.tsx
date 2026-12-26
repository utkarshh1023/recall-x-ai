import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAdd } from "@/components/Layout";
import { Sheet } from "@/components/Sheet";
import { Button, Dialog, Empty, Failure, Loading, Page, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { size, SOURCES } from "@/lib/text";
import type { Doc } from "@/lib/types";

const PAGE = 30;

export function DeleteDialog({ doc, onClose, onDone }: { doc: Doc; onClose: () => void; onDone: () => void }) {
  const cache = useQueryClient();
  const toast = useToast();
  const remove = useMutation({ mutationFn: () => api.delete(`/documents/${doc.id}`), onSuccess: () => { cache.invalidateQueries(); toast("Deleted"); onDone(); } });
  return <Dialog title="Delete this document?" onClose={onClose}><p>“{doc.title}” will be removed with its passages, search entries, graph links and the original file. This cannot be undone.</p><Failure error={remove.error} />
    <div className="mt-6 flex justify-end gap-2"><Button onClick={onClose}>Keep it</Button><Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate()}>Delete</Button></div></Dialog>;
}

export default function Library() {
  const [params, setParams] = useSearchParams();
  const add = useAdd();
  const [deleting, setDeleting] = useState<Doc | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const q = params.get("q") ?? "", category = params.get("category") ?? "", type = params.get("type") ?? "", sort = params.get("sort") ?? "newest";
  const set = (key: string, value: string) => { setLimit(PAGE); setParams((p) => { value ? p.set(key, value) : p.delete(key); return p; }, { replace: true }); };
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api.get<string[]>("/documents/categories") });
  const list = useQuery({
    queryKey: ["documents", q, category, type, sort, limit], placeholderData: keepPreviousData,
    queryFn: () => api.get<{ total: number; items: Doc[] }>(`/documents?${new URLSearchParams({ q, category, source_type: type, sort, limit: String(limit) })}`),
    refetchInterval: (s) => (s.state.data?.items.some((d) => d.status === "queued" || d.status === "processing") ? 1500 : false),
  });
  const filtered = !!(q || category || type);
  return (
    <Page title="Library" intro={list.data ? `${list.data.total} ${list.data.total === 1 ? "document" : "documents"}` : undefined} actions={<Button variant="primary" onClick={() => add()}><Plus size={17} />Add</Button>}>
      {deleting && <DeleteDialog doc={deleting} onClose={() => setDeleting(null)} onDone={() => setDeleting(null)} />}
      <div className="mb-5 flex flex-wrap gap-2">
        <input type="search" aria-label="Filter by title" placeholder="Filter by title" className="field w-64 py-1.5" defaultValue={q} onChange={(e) => set("q", e.target.value)} />
        <select aria-label="Category" className="field w-auto py-1.5" value={category} onChange={(e) => set("category", e.target.value)}><option value="">Any category</option>{categories.data?.map((c) => <option key={c}>{c}</option>)}</select>
        <select aria-label="Type" className="field w-auto py-1.5" value={type} onChange={(e) => set("type", e.target.value)}><option value="">Any type</option>{Object.entries(SOURCES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <select aria-label="Sort" className="field w-auto py-1.5" value={sort} onChange={(e) => set("sort", e.target.value)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="title">By title</option></select>
      </div>
      <Failure error={list.error} />{list.isPending && <Loading />}
      {list.data && (!list.data.items.length ? (filtered ? <Empty title="No documents match">Change or clear the filters above.</Empty>
        : <Empty title="Nothing here yet" action={<Button variant="primary" onClick={() => add()}>Add files</Button>}>Add PDFs, Word files, notes, images, recordings or web pages.</Empty>) : (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(11.5rem,1fr))] gap-x-5 gap-y-7">{list.data.items.map((d) => (
          <li key={d.id} className="group relative min-w-0"><Sheet doc={d} />
            <div className="mt-2 flex min-h-8 items-center gap-2 text-sm text-soft"><span className="min-w-0 flex-1 truncate">{[d.category, ...d.tags.map((t) => `#${t}`)].filter(Boolean).join(" ") || size(d.size_bytes)}</span>
              <button type="button" aria-label={`Delete ${d.title}`} onClick={() => setDeleting(d)} className="rounded-lg p-1.5 hover:bg-white/10 hover:text-bad md:opacity-0 md:focus:opacity-100 md:group-hover:opacity-100"><Trash2 size={15} /></button></div>
          </li>))}</ul>))}
      {list.data && list.data.total > list.data.items.length && <Button className="mt-5" onClick={() => setLimit((n) => Math.min(200, n + PAGE))} disabled={limit >= 200}>Show more</Button>}
    </Page>
  );
}
