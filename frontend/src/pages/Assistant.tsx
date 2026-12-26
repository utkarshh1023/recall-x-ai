import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowUp, Copy, Plus, Square, ThumbsDown, ThumbsUp, Trash2 } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { Answer } from "@/components/Answer";
import { useAdd } from "@/components/Layout";
import { Button, Evidence, Failure, Loading, useToast } from "@/components/ui";
import { api, chat } from "@/lib/api";
import { ago, place } from "@/lib/text";
import type { Conversation, Doc, Message, Source } from "@/lib/types";

function Checks({ m }: { m: Message }) {
  const v = m.meta.validation;
  if (!v || !m.meta.answered) return null;
  const problems = [v.unsupported.length && `${v.unsupported.length} ${v.unsupported.length === 1 ? "claim is" : "claims are"} not backed by the cited source`,
    v.uncited && `${v.uncited} without a citation`, v.removed.length && `${v.removed.length} invented ${v.removed.length === 1 ? "citation" : "citations"} removed`].filter(Boolean);
  if (!problems.length) return <span className="text-soft">Every claim matched its source</span>;
  return <details className="text-marker"><summary className="cursor-pointer"><AlertTriangle size={14} className="mr-1.5 inline" aria-hidden />{problems.join(", ")}</summary>
    <ul className="mt-2 list-disc pl-5 text-ink">{v.unsupported.map((u) => <li key={u.claim}>{u.claim}</li>)}</ul></details>;
}

function Sources({ sources, active, setActive }: { sources: Source[]; active: number | null; setActive: (n: number) => void }) {
  useEffect(() => { if (active) document.getElementById(`source-${active}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [active]);
  return (
    <aside aria-label="Sources" className="space-y-3 overflow-y-auto border-white/10 p-5 lg:h-dvh lg:border-l">
      <h2 className="text-lg">Sources</h2>
      {!sources.length && <p className="text-soft">The passages behind an answer appear here. Press a number in the answer to find its source.</p>}
      {sources.map((s) => (
        <article key={s.number} id={`source-${s.number}`} onClick={() => setActive(s.number)} className={`paper cursor-pointer p-4 transition-[transform,box-shadow] ${active === s.number ? "-translate-y-0.5 ring-2 ring-marker" : "opacity-90 hover:opacity-100"}`}>
          <h3 className="flex items-baseline gap-2 font-sans text-[.95rem]"><span className="rounded bg-marker px-1.5 text-xs font-bold text-night">{s.number}</span>
            {s.document_id ? <Link to={`/app/library/${s.document_id}#${s.chunk_id}`} className="font-semibold hover:underline">{s.title}</Link> : s.title}</h3>
          <p className="paper-faint mb-2 mt-0.5 text-sm">{place(s)}</p>
          <p className={`whitespace-pre-line break-words text-sm leading-relaxed ${active === s.number ? "" : "line-clamp-6"}`}>{s.snippet ? <Evidence text={s.snippet} sentences={s.evidence} /> : "This source was deleted."}</p>
          {s.flagged && <p className="mt-2 text-sm text-[#8a5a00]"><AlertTriangle size={13} className="mr-1 inline" aria-hidden />This text looks like it is trying to give the AI instructions. It was treated as a quote.</p>}
        </article>
      ))}
    </aside>
  );
}

export default function Assistant() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const cache = useQueryClient();
  const toast = useToast();
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [scope, setScope] = useState("");
  const add = useAdd();
  const docs = useQuery({ queryKey: ["documents", "ready"], queryFn: () => api.get<{ items: Doc[] }>("/documents?status=ready&limit=200&sort=title") });
  const ideas = useQuery({ queryKey: ["suggestions", scope, docs.data?.items.length], queryFn: () => api.get<string[]>(`/chat/suggestions${scope ? `?document_id=${scope}` : ""}`) });
  const [live, setLive] = useState<{ text: string; status: string; sources: Source[] } | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [shown, setShown] = useState<{ id: string; n: number | null } | null>(null);
  const abort = useRef<AbortController | null>(null);
  const streamingInto = useRef<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: () => api.get<Conversation[]>("/conversations") });
  const history = useQuery({ queryKey: ["conversation", id], queryFn: () => api.get<Message[]>(`/conversations/${id}`), enabled: !!id && streamingInto.current !== id, staleTime: 0 });

  useEffect(() => { if (id !== streamingInto.current) { abort.current?.abort(); setLive(null); setMessages([]); setShown(null); setError(null); streamingInto.current = null; } }, [id]);
  useEffect(() => { if (history.data && !abort.current) setMessages(history.data); }, [history.data]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [messages.length, live?.text]);
  useEffect(() => () => abort.current?.abort(), []);

  const ask = useCallback(async (question: string) => {
    if (!question.trim() || abort.current) return;
    const control = new AbortController();
    abort.current = control;
    setDraft(""); setError(null); setShown(null);
    setMessages((m) => [...m, { id: crypto.randomUUID(), role: "user", content: question, citations: [], meta: {}, created_at: new Date().toISOString() }]);
    setLive({ text: "", status: "Searching your knowledge", sources: [] });
    try {
      await chat({ message: question, conversation_id: id ?? null, document_ids: scope ? [scope] : [] }, (e) => {
        if (control.signal.aborted) return;
        if (e.type === "start") { streamingInto.current = e.conversation_id; if (!id) navigate(`/app/assistant/${e.conversation_id}`, { replace: true, state: null }); }
        else if (e.type === "status") setLive((l) => l && { ...l, status: e.text });
        else if (e.type === "sources") setLive((l) => l && { ...l, sources: e.sources });
        else if (e.type === "delta") setLive((l) => l && { ...l, text: l.text + e.text });
        else if (e.type === "error") setError(new Error(e.message));
        else if (e.type === "done") { setMessages((m) => [...m, e.message]); setShown({ id: e.message.id, n: null }); setLive(null); }
      }, control.signal);
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError(e as Error);
    } finally {
      if (abort.current === control) { abort.current = null; setLive(null); }
      cache.invalidateQueries({ queryKey: ["conversations"] });
    }
  }, [id, navigate, cache, scope]);

  const started = useRef(false);
  useEffect(() => { // a question handed over from the overview page
    const q = (location.state as { ask?: string } | null)?.ask;
    if (q && !started.current) { started.current = true; navigate(".", { replace: true, state: null }); void ask(q); }
  }, [location.state, ask, navigate]);

  const submit = (e: FormEvent) => { e.preventDefault(); void ask(draft); };
  const keys = (e: KeyboardEvent) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void ask(draft); } };
  const remove = async (c: Conversation) => { await api.delete(`/conversations/${c.id}`).catch((e) => toast(e.message, true)); cache.invalidateQueries({ queryKey: ["conversations"] }); if (c.id === id) navigate("/app/assistant"); };
  const rate = (m: Message, rating: 1 | -1) => api.post(`/messages/${m.id}/feedback`, { rating }).then(() => toast("Thanks, saved")).catch((e) => toast(e.message, true));
  const last = [...messages].reverse().find((m) => m.role === "assistant");
  const selected = messages.find((m) => m.id === shown?.id) ?? last;
  const sources = live ? live.sources : selected?.citations ?? [];

  return (
    <div className="lg:grid lg:h-dvh lg:grid-cols-[1fr_21rem] xl:grid-cols-[13rem_1fr_22rem]">
      <nav aria-label="Conversations" className="hidden overflow-y-auto border-r border-white/10 p-3 xl:block">
        <Button className="mb-3 w-full" onClick={() => navigate("/app/assistant")}><Plus size={16} />New question</Button>
        <ul className="space-y-0.5">{conversations.data?.map((c) => (
          <li key={c.id} className={`group flex items-center rounded-lg ${c.id === id ? "bg-raised" : "hover:bg-panel"}`}>
            <Link to={`/app/assistant/${c.id}`} className="min-w-0 flex-1 px-3 py-2"><span className="block truncate">{c.title}</span><span className="text-sm text-soft">{ago(c.updated_at)}</span></Link>
            <button type="button" aria-label={`Delete ${c.title}`} onClick={() => remove(c)} className="mr-1 rounded p-1.5 text-soft opacity-0 hover:text-bad focus:opacity-100 group-hover:opacity-100"><Trash2 size={14} /></button>
          </li>))}</ul>
      </nav>
      <section className="flex min-h-[70dvh] min-w-0 flex-col lg:h-dvh">
        <div className="flex-1 overflow-y-auto px-5 py-8 md:px-8"><div className="mx-auto max-w-3xl space-y-8">
          {!messages.length && !live && (id && history.isPending ? <Loading /> : <div className="pt-[8vh]"><h1 className="text-4xl">What do you want back?</h1><p className="mt-2 text-lg text-soft">Answers come only from your files, with the line they came from.</p>
            {docs.data && !docs.data.items.length ? <Button variant="primary" className="mt-6" onClick={add}>Add a file first</Button>
              : <ul className="mt-7 grid gap-3 sm:grid-cols-2">{ideas.data?.map((s) => <li key={s}><button type="button" onClick={() => ask(s)} className="glass h-full w-full rounded-xl px-4 py-3.5 text-left transition-colors hover:border-action">{s}</button></li>)}</ul>}</div>)}
          {messages.map((m) => m.role === "user" ? <h2 key={m.id} className="border-t border-line pt-8 text-2xl first:border-0 first:pt-0">{m.content}</h2> : (
            <article key={m.id} className="space-y-3">
              {m.meta.notice && <p className="text-marker">{m.meta.notice}</p>}
              <Answer text={m.content} active={selected?.id === m.id ? shown?.n : null} onCite={(n) => setShown({ id: m.id, n })} />
              {!m.meta.answered && !!m.meta.closest?.length && <p className="text-soft">Closest documents: {m.meta.closest.map((c, i) => <span key={c.document_id}>{i > 0 && ", "}<Link className="text-action hover:underline" to={`/app/library/${c.document_id}`}>{c.title}</Link></span>)}</p>}
              <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
                <Checks m={m} /><span className="text-soft">{m.meta.mode === "extractive" ? "Quoted without a language model" : m.meta.mode}, {((m.meta.total_ms ?? 0) / 1000).toFixed(1)} s</span>
                <span className="flex"><button type="button" aria-label="Copy answer" onClick={() => navigator.clipboard.writeText(m.content).then(() => toast("Copied"), () => toast("Copying was blocked by the browser", true))} className="rounded p-1.5 text-soft hover:text-ink"><Copy size={15} /></button><button type="button" aria-label="Good answer" onClick={() => rate(m, 1)} className="rounded p-1.5 text-soft hover:text-good"><ThumbsUp size={15} /></button>
                  <button type="button" aria-label="Bad answer" onClick={() => rate(m, -1)} className="rounded p-1.5 text-soft hover:text-bad"><ThumbsDown size={15} /></button></span>
              </footer>
            </article>))}
          {live && <article aria-busy><p role="status" className="mb-3 flex items-center gap-2.5 text-soft"><span className="h-3 w-10 animate-pulse rounded bg-marker/50" />{live.status}</p>{live.text && <Answer text={live.text} onCite={() => {}} />}</article>}
          <Failure error={error ?? history.error} /><div ref={end} />
        </div></div>
        <form onSubmit={submit} className="sticky bottom-16 px-5 pb-5 pt-3 md:bottom-0 md:px-8"><div className="glass mx-auto max-w-3xl rounded-2xl p-2.5 focus-within:border-action"><div className="flex items-end gap-2">
          <textarea aria-label="Your question" rows={1} value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={keys} maxLength={4000} placeholder={messages.length ? "Ask a follow-up" : "Ask your library"} className="field-sizing-content max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-soft/70" />
          {live ? <Button aria-label="Stop" onClick={() => abort.current?.abort()} className="px-2.5"><Square size={16} /></Button> : <Button type="submit" variant="primary" aria-label="Ask" disabled={!draft.trim()} className="px-2.5"><ArrowUp size={18} /></Button>}</div>
          {!!docs.data?.items.length && <label className="mt-1 flex items-center gap-1.5 px-2 text-sm text-soft">Look in <select value={scope} onChange={(e) => setScope(e.target.value)} className="min-w-0 max-w-[16rem] truncate rounded-md bg-transparent py-0.5 text-ink outline-none [&>option]:bg-panel"><option value="">all files</option>{docs.data.items.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}</select></label>}
        </div></form>
      </section>
      <Sources sources={sources} active={live ? null : shown?.n ?? null} setActive={(n) => selected && setShown({ id: selected.id, n })} />
    </div>
  );
}
