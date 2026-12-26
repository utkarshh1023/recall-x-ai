import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Brain, FileText, MessageSquareText, Search } from "lucide-react";
import { motion } from "motion/react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAdd } from "@/components/Layout";
import { Sheet } from "@/components/Sheet";
import { Button, Failure, Loading, Panel, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ago } from "@/lib/text";
import type { Doc } from "@/lib/types";

interface Data {
  totals: { documents: number; memories: number; suggestions: number; entities: number; relationships: number };
  categories: { name: string; count: number }[];
  processing: { id: string; title: string; status: string; error: string }[];
  activity: { kind: string; text: string; id: string; at: string }[];
  recommendations: { id: string; title: string; because: string }[];
}
const ICON = { document: FileText, memory: Brain, search: Search, chat: MessageSquareText } as const;
const VERB = { document: "Added", memory: "Remembered", search: "Searched", chat: "Asked" } as const;

function Fan({ docs }: { docs: Doc[] }) {
  return (
    <div className="relative hidden h-72 lg:block" style={{ perspective: 1200 }}>
      {docs.slice(0, 3).map((d, i) => (
        <motion.div key={d.id} initial={{ opacity: 0, x: 0, rotateZ: 0 }} animate={{ opacity: 1, x: `${i * 42}%`, y: i * 14, rotateZ: -5 + i * 5, rotateY: -10 }}
          transition={{ type: "spring", stiffness: 110, damping: 17, delay: i * 0.06 }} style={{ zIndex: 3 - i }} className="absolute left-0 top-3 w-[13.5rem]"><Sheet doc={d} className="h-64" /></motion.div>
      ))}
    </div>
  );
}

function Welcome() {
  const add = useAdd();
  const cache = useQueryClient();
  const toast = useToast();
  const samples = useMutation({ mutationFn: () => api.post<{ added: number }>("/documents/samples"), onSuccess: (r) => { cache.invalidateQueries(); toast(`${r.added} sample files added`); }, onError: (e) => toast(e.message, true) });
  return (
    <div className="grid items-center gap-10 py-6 lg:grid-cols-[1fr_24rem]">
      <div>
        <h1 className="max-w-[16ch] text-5xl">Put something in. Ask for it later.</h1>
        <p className="mt-4 max-w-[52ch] text-lg text-soft">Start with a file you often look things up in: your resume, lecture notes, a project PDF, a meeting recording. You can also drop files anywhere on this page.</p>
        <div className="mt-7 flex flex-wrap gap-3"><Button variant="primary" className="px-5 py-2.5" onClick={add}>Add your first file</Button><Button className="px-5 py-2.5" busy={samples.isPending} onClick={() => samples.mutate()}>{samples.isPending ? "Adding files" : "Try it with sample files"}</Button></div>
      </div>
      <div aria-hidden className="relative hidden h-72 lg:block">{[8, 0, -7].map((r, i) => (
        <div key={r} className="paper absolute inset-x-10 top-2 h-64 space-y-3 p-6" style={{ rotate: `${r}deg`, opacity: 0.45 + i * 0.27 }}>{[60, 100, 92, 100, 74, 96, 40].map((w, j) => <div key={j} className={`h-2.5 rounded-sm ${i === 2 && j === 3 ? "bg-[#ffd166]" : "bg-[#c9d1e0]"}`} style={{ width: `${w}%` }} />)}</div>))}</div>
    </div>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const { data, error, isPending } = useQuery({
    queryKey: ["dashboard"], queryFn: () => api.get<Data>("/dashboard"),
    refetchInterval: (s) => (s.state.data?.processing.some((p) => p.status !== "failed") ? 1500 : false),
  });
  const reading = data?.processing.filter((p) => p.status !== "failed").length ?? 0;
  const recent = useQuery({ queryKey: ["documents", "recent"], queryFn: () => api.get<{ items: Doc[] }>("/documents?limit=6"), refetchInterval: reading ? 1500 : false });
  const ideas = useQuery({ queryKey: ["suggestions", data?.totals.documents, reading], queryFn: () => api.get<string[]>("/chat/suggestions"), enabled: !!data?.totals.documents });
  const go = (text: string) => { if (text.trim()) navigate("/app/assistant", { state: { ask: text.trim() } }); };
  const submit = (e: FormEvent) => { e.preventDefault(); go(q); };
  const docs = recent.data?.items ?? [];
  const most = Math.max(1, ...(data?.categories.map((c) => c.count) ?? []));

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-10 md:px-8">
      <Failure error={error} />
      {isPending ? <Loading /> : data && (data.totals.documents === 0 ? <Welcome /> : <>
        <section className="grid items-center gap-8 lg:grid-cols-[1fr_25rem]">
          <div className="min-w-0">
            <h1 className="text-[clamp(2rem,4.5vw,3.1rem)]">What do you want back, {user?.name.split(" ")[0]}?</h1>
            <form onSubmit={submit} className="glass mt-6 flex items-center gap-2 rounded-2xl p-2 pl-5 focus-within:border-action">
              <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Ask your library" placeholder="Ask in English or Hinglish" className="min-w-0 flex-1 bg-transparent py-2.5 text-lg outline-none placeholder:text-soft/70" maxLength={4000} />
              <Button type="submit" variant="primary" aria-label="Ask" className="h-11 w-11 rounded-xl px-0"><ArrowUp size={20} /></Button>
            </form>
            {!!ideas.data?.length && <ul className="mt-4 flex flex-wrap gap-2">{ideas.data.slice(0, 4).map((s) => <li key={s} className="min-w-0"><button type="button" onClick={() => go(s)} className="max-w-full truncate rounded-full border border-white/10 bg-white/[.04] px-3.5 py-1.5 text-[.92rem] text-soft transition-colors hover:border-action hover:text-ink">{s}</button></li>)}</ul>}
          </div>
          <Fan docs={docs} />
        </section>

        {reading > 0 && <p role="status" className="mt-8 flex items-center gap-3 text-soft"><span className="h-3 w-12 animate-pulse rounded bg-marker/60" />Reading {reading} {reading === 1 ? "file" : "files"}. You can already ask about the finished ones.</p>}
        {data.processing.filter((p) => p.status === "failed").map((p) => <p key={p.id} className="mt-3 text-bad"><Link to={`/app/library/${p.id}`} className="underline">{p.title}</Link>: {p.error}</p>)}
        {data.totals.suggestions > 0 && <Link to="/app/memories?show=suggested" className="mt-8 block rounded-2xl border border-marker/40 bg-marker/[.06] px-5 py-3.5 hover:bg-marker/10">{data.totals.suggestions} suggested {data.totals.suggestions === 1 ? "memory is" : "memories are"} waiting for your decision</Link>}

        <dl className="mt-10 grid grid-cols-2 gap-px overflow-hidden rounded-2xl bg-white/10 sm:grid-cols-4">
          {([["Documents", data.totals.documents, "/app/library"], ["Memories", data.totals.memories, "/app/memories"], ["People, tools and ideas", data.totals.entities, "/app/graph"], ["Links between them", data.totals.relationships, "/app/graph"]] as const).map(([label, n, to]) => (
            <Link key={label} to={to} className="flex flex-col-reverse justify-end bg-[#131d32] px-5 py-4 transition-colors hover:bg-[#1b2844]"><dt className="text-soft">{label}</dt><dd className="font-display text-3xl font-semibold">{n.toLocaleString()}</dd></Link>))}
        </dl>

        <div className="mt-5 grid grid-cols-1 items-start gap-5 lg:grid-cols-3">
          <Panel title="Recent activity" className="lg:col-span-2">
            <ul className="space-y-3">{data.activity.map((a) => {
              const Icon = ICON[a.kind as keyof typeof ICON];
              return <li key={a.kind + a.id} className="flex items-center gap-3"><span aria-hidden className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white/[.07] text-soft"><Icon size={15} /></span>
                <span className="min-w-0 flex-1 truncate"><span className="text-soft">{VERB[a.kind as keyof typeof VERB]} </span>{a.kind === "document" ? <Link to={`/app/library/${a.id}`} className="hover:text-action">{a.text}</Link> : a.text}</span>
                <time className="shrink-0 text-sm text-soft">{ago(a.at)}</time></li>;
            })}</ul>
          </Panel>
          <div className="min-w-0 space-y-5">
            {data.categories.length > 0 && <Panel title="What it's about">
              <ul className="space-y-2.5">{data.categories.map((c) => (
                <li key={c.name}><Link to={`/app/library?category=${encodeURIComponent(c.name)}`} className="group block"><span className="flex justify-between"><span className="group-hover:text-action">{c.name}</span><span className="text-soft">{c.count}</span></span>
                  <span className="mt-1 block h-1.5 rounded bg-white/[.07]"><span className="block h-full rounded bg-[#338ced]" style={{ width: `${(c.count / most) * 100}%` }} /></span></Link></li>))}</ul></Panel>}
            {data.recommendations.length > 0 && <Panel title="Worth another look"><ul className="space-y-3">{data.recommendations.map((r) => <li key={r.id}><Link to={`/app/library/${r.id}`} className="hover:text-action">{r.title}</Link><span className="block text-sm text-soft">Close to {r.because}</span></li>)}</ul></Panel>}
          </div>
        </div>
      </>)}
    </div>
  );
}
