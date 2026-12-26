import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { Answer } from "@/components/Answer";
import { Button, Empty, Evidence, Failure, Loading, Page, Panel, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import type { Doc, Source } from "@/lib/types";

type Agent = "research" | "summarise" | "memory" | "knowledge" | "organise";
interface Run {
  id: string; steps: { tool: string; input: string; result: string }[];
  output: { answer?: string; sources?: Source[]; summary?: string; suggestions?: { id: string; kind: string; content: string }[]; connections?: { a: Ref; b: Ref; shared: string[] }[]; proposals?: Proposal[] };
}
interface Ref { id: string; title: string }
interface Proposal { document_id: string; title: string; category: string; confidence: number; tags: string[]; current_category: string; current_tags: string[] }
const AGENTS: Record<Agent, { name: string; text: string; run: string; needs?: "question" | "document" }> = {
  research: { name: "Research", text: "Searches your library several times and writes one cited answer.", run: "Start research", needs: "question" },
  summarise: { name: "Summarize", text: "Condenses one long document.", run: "Summarize", needs: "document" },
  memory: { name: "Suggest memories", text: "Picks statements worth keeping. They wait for your approval.", run: "Look for memories", needs: "document" },
  knowledge: { name: "Find connections", text: "Shows which documents talk about the same things.", run: "Find connections" },
  organise: { name: "Organize", text: "Proposes a category and tags. You apply the ones you like.", run: "Propose changes" },
};
const DocLink = ({ d }: { d: Ref }) => <Link to={`/app/library/${d.id}`} className="text-action hover:underline">{d.title}</Link>;

function Proposals({ items }: { items: Proposal[] }) {
  const [applied, setApplied] = useState<string[]>([]);
  const cache = useQueryClient();
  const toast = useToast();
  const apply = useMutation({ mutationFn: (p: Proposal) => api.patch(`/documents/${p.document_id}`, { category: p.category, tags: [...new Set([...p.current_tags, ...p.tags])] }), onSuccess: (_, p) => { setApplied((a) => [...a, p.document_id]); cache.invalidateQueries({ queryKey: ["documents"] }); }, onError: (e) => toast(e.message, true) });
  if (!items.length) return <p>Everything is already in order.</p>;
  return <ul className="divide-y divide-line">{items.map((p) => <li key={p.document_id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3"><div className="min-w-0 flex-1"><DocLink d={{ id: p.document_id, title: p.title }} /><p className="text-soft">{p.category !== p.current_category ? `${p.current_category} to ${p.category}` : p.category}, {p.tags.map((t) => `#${t}`).join(" ")}</p></div><Button disabled={applied.includes(p.document_id)} onClick={() => apply.mutate(p)}>{applied.includes(p.document_id) ? "Applied" : "Apply"}</Button></li>)}</ul>;
}

function Output({ run }: { run: Run }) {
  const o = run.output;
  const [active, setActive] = useState<number | null>(null);
  return (
    <Panel title="Result" className="mt-6">
      {(o.answer ?? o.summary) !== undefined && <Answer text={(o.answer ?? o.summary)!} active={active} onCite={setActive} />}
      {o.answer && !!o.sources?.length && <ol className="mt-5 space-y-2 border-t border-line pt-4">{o.sources.map((s) => <li key={s.number} className={active === s.number ? "" : "text-soft"}><span className="mr-2 rounded bg-marker/20 px-1.5 text-xs font-bold text-marker">{s.number}</span>{s.document_id && <DocLink d={{ id: s.document_id, title: s.title }} />}{active === s.number && <p className="mt-1"><Evidence text={s.snippet} sentences={s.evidence} /></p>}</li>)}</ol>}
      {o.suggestions && (o.suggestions.length ? <><ul className="list-disc space-y-1.5 pl-5">{o.suggestions.map((s) => <li key={s.id}>{s.content}</li>)}</ul><Link to="/app/memories?show=suggested" className="mt-4 inline-block text-action hover:underline">Approve or dismiss them</Link></> : <p>Nothing in this document looked worth keeping as a separate memory.</p>)}
      {o.connections && (o.connections.length ? <ul className="space-y-3">{o.connections.map((c) => <li key={c.a.id + c.b.id}><DocLink d={c.a} /> and <DocLink d={c.b} /><p className="text-soft">Both mention {c.shared.slice(0, 6).join(", ")}</p></li>)}</ul> : <p>No two documents share a distinctive topic yet.</p>)}
      {o.proposals && <Proposals items={o.proposals} />}
      {run.steps.length > 0 && <details className="mt-5 text-sm text-soft"><summary className="cursor-pointer">What the agent did</summary><ol className="mt-2 list-decimal space-y-1 pl-5">{run.steps.map((s, i) => <li key={i}>{s.tool}: {s.input}. {s.result}</li>)}</ol></details>}
    </Panel>
  );
}

function Insights() {
  const topics = useQuery({ queryKey: ["topics"], queryFn: () => api.get<{ label: string; size: number; documents: Ref[] }[]>("/insights/topics") });
  const doubles = useQuery({ queryKey: ["doubles"], queryFn: () => api.get<{ a: Ref; b: Ref; similarity: number }[]>("/insights/duplicates") });
  const conflicts = useQuery({ queryKey: ["conflicts"], queryFn: () => api.get<{ a: { document_id: string; title: string; text: string }; b: { document_id: string; title: string; text: string } }[]>("/insights/inconsistencies") });
  return (
    <div className="mt-12 grid gap-5 lg:grid-cols-2">
      <Panel title="Topics in your library" className="lg:col-span-2">{topics.isPending ? <Loading /> : topics.data?.length ? <ul className="grid gap-x-8 gap-y-5 sm:grid-cols-2 lg:grid-cols-3">{topics.data.map((t) => <li key={t.label}><h3 className="text-base">{t.label}</h3><ul className="mt-1 text-soft">{t.documents.slice(0, 4).map((d) => <li key={d.id} className="truncate"><Link to={`/app/library/${d.id}`} className="hover:text-ink">{d.title}</Link></li>)}{t.size > 4 && <li>and {t.size - 4} more</li>}</ul></li>)}</ul> : <p className="text-soft">Topics appear once you have six documents.</p>}</Panel>
      <Panel title="Numbers that disagree">{conflicts.isPending ? <Loading /> : conflicts.data?.length ? <ul className="space-y-4">{conflicts.data.map((c, i) => <li key={i} className="space-y-1">{[c.a, c.b].map((s) => <p key={s.document_id}>“{s.text}” <span className="text-soft">in <DocLink d={{ id: s.document_id, title: s.title }} /></span></p>)}</li>)}</ul> : <p className="text-soft">No two documents state the same thing with different numbers.</p>}</Panel>
      <Panel title="Nearly the same document">{doubles.isPending ? <Loading /> : doubles.data?.length ? <ul className="space-y-3">{doubles.data.map((d) => <li key={d.a.id + d.b.id}><DocLink d={d.a} /> and <DocLink d={d.b} /> <span className="text-soft">{Math.round(d.similarity * 100)}% alike</span></li>)}</ul> : <p className="text-soft">No near-duplicates.</p>}</Panel>
    </div>
  );
}

export default function Workbench() {
  const [agent, setAgent] = useState<Agent>("research");
  const cache = useQueryClient();
  const docs = useQuery({ queryKey: ["documents", "ready"], queryFn: () => api.get<{ items: Doc[] }>("/documents?status=ready&limit=200&sort=title") });
  const run = useMutation({ mutationFn: (body: object) => api.post<Run>(`/agents/${agent}`, body), onSuccess: () => { cache.invalidateQueries({ queryKey: ["memories"] }); cache.invalidateQueries({ queryKey: ["dashboard"] }); } });
  const a = AGENTS[agent];
  const submit = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); const v = new FormData(e.currentTarget).get("value"); run.mutate(a.needs === "question" ? { question: v } : a.needs === "document" ? { document_id: v } : {}); };
  return (
    <Page title="Agents" intro="Each agent can only read your library. Anything that would change it comes back as a proposal.">
      {docs.data && !docs.data.items.length ? <Empty title="Agents need something to read">Add documents to your library first.</Empty> : <>
        <div role="group" aria-label="Agent" className="flex flex-wrap gap-1">{(Object.keys(AGENTS) as Agent[]).map((k) => <button key={k} type="button" aria-pressed={agent === k} onClick={() => { setAgent(k); run.reset(); }} className={`rounded-lg px-3.5 py-2 ${agent === k ? "bg-raised" : "text-soft hover:text-ink"}`}>{AGENTS[k].name}</button>)}</div>
        <form key={agent} onSubmit={submit} className="mt-4 space-y-3"><p className="text-soft">{a.text}</p><div className="flex flex-wrap gap-2">
          {a.needs === "question" && <input name="value" aria-label="Question" required minLength={3} maxLength={1000} className="field min-w-0 flex-1 basis-72" placeholder="How do our services exchange events, and why did we choose that?" />}
          {a.needs === "document" && <select name="value" aria-label="Document" required className="field min-w-0 flex-1 basis-72">{docs.data?.items.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}</select>}
          <Button type="submit" variant="primary" busy={run.isPending}>{run.isPending ? "Working" : a.run}</Button></div></form>
        <div className="mt-4"><Failure error={run.error} /></div>{run.data && <Output key={run.data.id} run={run.data} />}<Insights /></>}
    </Page>
  );
}
