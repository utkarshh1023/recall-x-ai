import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, History, Pencil, Plus, Trash2, X } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button, Dialog, Empty, Failure, Field, Loading, Page, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago } from "@/lib/text";
import type { Memory } from "@/lib/types";

export const KINDS = [["episodic", "Event"], ["semantic", "Fact"], ["procedural", "How-to"], ["project", "Project"], ["preference", "Preference"]] as const;
const label = (kind: string) => KINDS.find(([k]) => k === kind)?.[1] ?? kind;

export function MemoryForm({ initial, id, chunkId, replace, onDone }: { initial?: Partial<Memory>; id?: string; chunkId?: string; replace?: boolean; onDone: () => void }) {
  const cache = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: (b: Record<string, unknown>) => replace ? api.post<Memory>(`/memories/${id}/supersede`, { content: b.content }) : id ? api.patch<Memory>(`/memories/${id}`, b) : api.post<Memory>("/memories", { ...b, chunk_id: chunkId ?? null }),
    onSuccess: (m) => { cache.invalidateQueries({ queryKey: ["memories"] }); cache.invalidateQueries({ queryKey: ["dashboard"] }); toast(m.duplicates.length ? "Remembered. It repeats another memory; you can merge them." : "Remembered"); onDone(); },
  });
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(Object.fromEntries(new FormData(e.currentTarget))); };
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label={replace ? "What is true now?" : "What should be remembered?"} hint={replace ? "The old statement is kept as outdated and no longer used in answers." : undefined}>{(i) => <textarea id={i} name="content" className="field min-h-28" required maxLength={2000} defaultValue={initial?.content} />}</Field>
      {!replace && <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Type">{(i) => <select id={i} name="kind" className="field" defaultValue={initial?.kind ?? "semantic"}>{KINDS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
        <Field label="Project (optional)">{(i) => <input id={i} name="project" className="field" maxLength={200} defaultValue={initial?.project} />}</Field></div>}
      <Failure error={save.error} /><Button type="submit" variant="primary" busy={save.isPending}>{replace ? "Replace" : id ? "Save changes" : "Remember"}</Button>
    </form>
  );
}

export default function Memories() {
  const [params, setParams] = useSearchParams();
  const show = params.get("show") ?? "active";
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [dialog, setDialog] = useState<{ type: "new" | "edit" | "replace"; memory?: Memory } | null>(null);
  const cache = useQueryClient();
  const toast = useToast();
  const all = useQuery({ queryKey: ["memories", "all"], queryFn: () => api.get<Memory[]>("/memories") });
  const duplicates = useQuery({ queryKey: ["memories", "duplicates"], queryFn: () => api.get<Memory[][]>("/memories/duplicates") });
  const act = useMutation({ mutationFn: ({ run }: { run: () => Promise<unknown>; said: string }) => run(), onSuccess: (_, v) => { cache.invalidateQueries({ queryKey: ["memories"] }); cache.invalidateQueries({ queryKey: ["dashboard"] }); toast(v.said); }, onError: (e) => toast(e.message, true) });
  const count = (s: string) => all.data?.filter((m) => m.status === s).length ?? 0;
  const rows = all.data?.filter((m) => m.status === show && (!kind || m.kind === kind) && m.content.toLowerCase().includes(q.toLowerCase())) ?? [];
  const del = (m: Memory, said: string) => act.mutate({ run: () => api.delete(`/memories/${m.id}`), said });
  return (
    <Page title="Memories" intro="Short statements RecallX may use in answers. Nothing is remembered without your say-so." actions={<Button variant="primary" onClick={() => setDialog({ type: "new" })}><Plus size={17} />New memory</Button>}>
      {dialog && <Dialog title={{ new: "New memory", edit: "Edit memory", replace: "Replace with something newer" }[dialog.type]} onClose={() => setDialog(null)}><MemoryForm initial={dialog.memory} id={dialog.memory?.id} replace={dialog.type === "replace"} onDone={() => setDialog(null)} /></Dialog>}
      <div className="mb-6 flex flex-wrap items-center gap-2">
        {(["active", "suggested", "outdated"] as const).map((s) => <button key={s} type="button" aria-pressed={show === s} onClick={() => setParams({ show: s })} className={`rounded-lg px-3 py-1.5 ${show === s ? "bg-raised" : "text-soft hover:text-ink"}`}>{{ active: "In use", suggested: "Suggested", outdated: "Outdated" }[s]} <span className="text-soft">{count(s)}</span></button>)}
        <select aria-label="Type" className="field ml-auto w-auto py-1.5" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">Any type</option>{KINDS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <input type="search" aria-label="Filter memories" placeholder="Filter" className="field w-44 py-1.5" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {show === "active" && duplicates.data?.map((g) => <div key={g.map((m) => m.id).join()} className="mb-4 rounded-xl border border-marker/40 p-4"><p className="mb-2 font-medium">These say the same thing</p><ul className="mb-3 list-disc pl-5 text-soft">{g.map((m) => <li key={m.id}>{m.content}</li>)}</ul>
        <Button onClick={() => act.mutate({ run: () => api.post("/memories/merge", { keep_id: g[0].id, other_ids: g.slice(1).map((m) => m.id) }), said: "Merged" })}>Merge into one</Button></div>)}
      <Failure error={all.error} />{all.isPending && <Loading />}
      {all.data && !rows.length && <Empty title={{ active: "No memories yet", suggested: "No suggestions waiting", outdated: "Nothing outdated" }[show as "active"]}>{{ active: "Write one yourself, press “Remember this” on a passage, or let the memory agent suggest some.", suggested: "Run the memory agent on a document from the Agents page. You approve or dismiss each suggestion.", outdated: "When you replace a memory, the old version stays here as history." }[show as "active"]}</Empty>}
      <ul className="divide-y divide-line">{rows.map((m) => (
        <li key={m.id} className="grid gap-3 py-4 md:grid-cols-[6.5rem_1fr_auto]">
          <span className="text-soft">{label(m.kind)}</span>
          <div className="min-w-0"><p className="max-w-[70ch] break-words">{m.content}</p>
            <p className="mt-1 text-sm text-soft">{[m.project, m.origin === "agent" ? `suggested, ${Math.round(m.confidence * 100)}% sure` : "written by you", ago(m.updated_at)].filter(Boolean).join(", ")}
              {m.sources.map((s, i) => <span key={i}>, from <Link className="text-action hover:underline" to={`/app/library/${s.document_id}`}>{s.title}</Link></span>)}</p>
            {m.links.length > 0 && <details className="mt-1 text-sm text-soft"><summary className="cursor-pointer">{m.links.length} related</summary><ul className="mt-1 list-disc pl-5">{m.links.map((l) => <li key={l.id}>{l.content}</li>)}</ul></details>}</div>
          <div className="flex items-start gap-1">{m.status === "suggested" ? <>
            <Button onClick={() => act.mutate({ run: () => api.post(`/memories/${m.id}/approve`), said: "Remembered" })}><Check size={16} />Remember</Button><Button variant="ghost" onClick={() => del(m, "Dismissed")}><X size={16} />Dismiss</Button></> : <>
            {m.status === "active" && <><Button variant="ghost" aria-label="Edit" title="Edit" className="px-2" onClick={() => setDialog({ type: "edit", memory: m })}><Pencil size={16} /></Button><Button variant="ghost" aria-label="Replace with something newer" title="Replace with something newer" className="px-2" onClick={() => setDialog({ type: "replace", memory: m })}><History size={16} /></Button></>}
            <Button variant="ghost" aria-label="Delete" title="Delete" className="px-2 hover:text-bad" onClick={() => del(m, "Forgotten")}><Trash2 size={16} /></Button></>}</div>
        </li>))}</ul>
    </Page>
  );
}
