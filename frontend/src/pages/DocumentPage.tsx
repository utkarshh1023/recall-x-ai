import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bookmark, Download, RefreshCw, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { Button, Dialog, Failure, Field, Loading, Page, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, place, size, SOURCES, time } from "@/lib/text";
import type { Chunk, Doc } from "@/lib/types";
import { DeleteDialog } from "./Library";
import { KINDS, MemoryForm } from "./Memories";

export default function DocumentPage() {
  const { id = "" } = useParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const cache = useQueryClient();
  const toast = useToast();
  const [dialog, setDialog] = useState<"delete" | "edit" | null>(null);
  const [remember, setRemember] = useState<Chunk | null>(null);
  const page = useQuery({ queryKey: ["document", id], queryFn: () => api.get<{ document: Doc; chunks: Chunk[] }>(`/documents/${id}`),
    refetchInterval: (q) => (["queued", "processing"].includes(q.state.data?.document.status ?? "") ? 1500 : false) });
  const d = page.data?.document;
  const related = useQuery({ queryKey: ["related", id], queryFn: () => api.get<{ id: string; title: string; similarity: number }[]>(`/documents/${id}/related`), enabled: d?.status === "ready" });
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api.get<string[]>("/documents/categories") });
  const refresh = () => { cache.invalidateQueries({ queryKey: ["document", id] }); cache.invalidateQueries({ queryKey: ["documents"] }); };
  const save = useMutation({ mutationFn: (body: object) => api.patch<Doc>(`/documents/${id}`, body), onSuccess: () => { refresh(); setDialog(null); toast("Changes saved"); } });
  const again = useMutation({ mutationFn: () => api.post(`/documents/${id}/reprocess`), onSuccess: refresh, onError: (e) => toast(e.message, true) });
  useEffect(() => { if (hash && page.data) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "center" }); }, [hash, !!page.data]);
  if (page.error) return <Page title="Document"><Failure error={page.error} /></Page>;
  if (!d) return <Page title="Document"><Loading /></Page>;
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); const f = new FormData(e.currentTarget);
    const category = String(f.get("category"));
    save.mutate({ title: f.get("title"), ...(category !== d.category ? { category } : {}), tags: String(f.get("tags")).split(",").map((t) => t.trim()).filter(Boolean) }); };
  const facts: [string, string][] = [["Type", SOURCES[d.source_type]], ["Category", d.category ? `${d.category}${d.category_source === "user" ? " (set by you)" : ` (${Math.round(d.category_confidence * 100)}% sure)`}` : ""],
    ["Added", ago(d.created_at)], ["Size", size(d.size_bytes)], ["Words", d.meta.words ? Number(d.meta.words).toLocaleString() : ""], ["Pages", String(d.meta.pages ?? "")], ["Read by OCR", (d.meta.ocr_pages as number[] | undefined)?.length ? `page ${(d.meta.ocr_pages as number[]).join(", ")}` : ""],
    ["Length", d.meta.duration_seconds ? time(Number(d.meta.duration_seconds)) : ""], ["Speakers", String(d.meta.speakers ?? "")], ["Author", String(d.meta.author ?? "")], ["Language", d.language], ["From", d.source_type === "url" ? d.source_ref : d.file_name]];
  return (
    <Page title={d.title} actions={<><Button onClick={() => setDialog("edit")}>Edit details</Button><Button onClick={() => api.download(`/documents/${id}/file`, d.file_name).catch((e) => toast(e.message, true))}><Download size={16} />Original</Button>
      <Button aria-label="Read again" title="Read again" busy={again.isPending || ["queued", "processing"].includes(d.status)} onClick={() => again.mutate()}><RefreshCw size={16} /></Button><Button variant="danger" aria-label="Delete" title="Delete" onClick={() => setDialog("delete")}><Trash2 size={16} /></Button></>}>
      {dialog === "delete" && <DeleteDialog doc={d} onClose={() => setDialog(null)} onDone={() => navigate("/app/library")} />}
      {dialog === "edit" && <Dialog title="Edit details" onClose={() => setDialog(null)}><form onSubmit={submit} className="space-y-4">
        <Field label="Title">{(i) => <input id={i} name="title" className="field" defaultValue={d.title} required maxLength={500} />}</Field>
        <Field label="Category" hint="Your choice also teaches RecallX how to file similar documents.">{(i) => <><input id={i} name="category" className="field" defaultValue={d.category} list="categories" maxLength={50} /><datalist id="categories">{categories.data?.map((c) => <option key={c}>{c}</option>)}</datalist></>}</Field>
        <Field label="Tags" hint="Separate with commas.">{(i) => <input id={i} name="tags" className="field" defaultValue={d.tags.join(", ")} />}</Field>
        <Failure error={save.error} /><Button type="submit" variant="primary" busy={save.isPending}>Save changes</Button></form></Dialog>}
      {remember && <Dialog title="Remember this" onClose={() => setRemember(null)}><MemoryForm initial={{ content: remember.text.slice(0, 400), kind: KINDS[1][0] }} chunkId={remember.id} onDone={() => setRemember(null)} /></Dialog>}
      {d.status === "failed" && <p role="alert" className="mb-6 rounded-lg bg-[#3a2233] px-4 py-3 text-bad">{d.error}. Fix the file and upload it again, or press “Read again”.</p>}
      {["queued", "processing"].includes(d.status) && <Loading label={`Reading: ${d.stage ?? "waiting"} ${d.progress ?? 0}%`} />}
      <div className="grid gap-10 lg:grid-cols-[1fr_17rem]">
        <div className="min-w-0 space-y-6">{page.data!.chunks.map((c, i) => {
          const where = place(c), same = i > 0 && place(page.data!.chunks[i - 1]) === where;
          return <section key={c.id} id={c.id} className={`group relative scroll-mt-8 ${hash === `#${c.id}` ? "rounded-lg bg-marker/10 p-4 ring-1 ring-marker/60" : ""}`}>
            {where && !same && <h2 className="mb-1.5 font-sans text-sm font-normal text-soft">{where[0].toUpperCase() + where.slice(1)}</h2>}
            <p className="max-w-[72ch] whitespace-pre-line break-words leading-relaxed">{c.text}</p>
            {c.injection_flag && <p className="mt-1.5 text-sm text-marker"><AlertTriangle size={13} className="mr-1 inline" aria-hidden />This passage looks like instructions aimed at an AI. RecallX never follows them.</p>}
            <button type="button" onClick={() => setRemember(c)} className="mt-1 inline-flex items-center gap-1.5 rounded text-sm text-soft hover:text-ink focus:opacity-100 lg:opacity-0 lg:group-hover:opacity-100"><Bookmark size={14} />Remember this</button>
          </section>; })}</div>
        <aside className="space-y-7">
          <dl className="space-y-2">{facts.filter(([, v]) => v && v !== "undefined" && v !== "0").map(([k, v]) => <div key={k} className="grid grid-cols-[6rem_1fr] gap-2"><dt className="text-soft">{k}</dt><dd className="min-w-0 break-words">{v}</dd></div>)}</dl>
          {d.tags.length > 0 && <div><h2 className="mb-2 text-lg">Tags</h2><p>{d.tags.map((t) => `#${t}`).join(" ")}</p></div>}
          {d.keywords.length > 0 && <div><h2 className="mb-2 text-lg">Key phrases</h2><p className="text-soft">{d.keywords.slice(0, 8).join(", ")}</p></div>}
          {!!related.data?.length && <div><h2 className="mb-2 text-lg">Related</h2><ul className="space-y-2">{related.data.map((r) => <li key={r.id} className="flex justify-between gap-3"><Link to={`/app/library/${r.id}`} className="hover:text-action">{r.title}</Link><span className="text-soft">{Math.round(r.similarity * 100)}%</span></li>)}</ul></div>}
        </aside>
      </div>
    </Page>
  );
}
