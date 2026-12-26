import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Failure, Loading, Page, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { SOURCES } from "@/lib/text";

interface Data {
  series: { day: string; added: number; documents: number; memories: number; searches: number; chats: number }[];
  sources: { name: string; count: number }[]; keywords: { name: string; count: number }[];
  search: { queries: number; answered_rate: number | null; retrieval_p50_ms: number | null; retrieval_p95_ms: number | null; chat_p50_ms: number | null; stages: { name: string; ms: number }[]; tokens: number; cost_usd: number; unanswered: string[] };
  feedback: { positive: number; negative: number };
}
interface Eval { at?: string; retrieval?: { params: Record<string, unknown>; metrics: Record<string, Record<string, number>> }; rag?: { params: { mode: string }; metrics: Record<string, number> } }
const BLUE = "#338ced", ORANGE = "#e76624";
const axis = { stroke: "#a9b6cc", fontSize: 12, tickLine: false, axisLine: false } as const;
const day = (d: string) => new Date(`${d}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const tip = { contentStyle: { background: "#212c42", border: "1px solid #2f3c56", borderRadius: 8 }, labelStyle: { color: "#edf1f8" }, itemStyle: { color: "#edf1f8" }, cursor: { fill: "#ffffff0d", stroke: "#a9b6cc" } } as const;
const Key = ({ items }: { items: [string, string][] }) => <span className="flex gap-4 text-sm text-soft">{items.map(([n, c]) => <span key={n} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />{n}</span>)}</span>;
const Plot = ({ children, height = 210 }: { children: ReactNode; height?: number }) => <div style={{ height }}><ResponsiveContainer width="100%" height="100%">{children as never}</ResponsiveContainer></div>;
const ms = (n: number | null) => (n === null ? "none yet" : n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${Math.round(n)} ms`);
const percent = (n: number | null | undefined) => (n === null || n === undefined ? "none yet" : `${Math.round(n * 100)}%`);

function Evaluation() {
  const { data } = useQuery({ queryKey: ["evaluation"], queryFn: () => api.get<Eval>("/analytics/evaluation"), staleTime: Infinity });
  if (!data?.retrieval) return <Panel title="Quality benchmark" className="lg:col-span-2"><p className="text-soft">Run <code className="rounded bg-raised px-1">python -m ml.evaluation.run_all</code> to measure retrieval and answer quality on the test set.</p></Panel>;
  const p = data.retrieval.params;
  return (
    <Panel title="Quality benchmark" className="lg:col-span-2">
      <p className="mb-4 max-w-[80ch] text-soft">Measured on the project's test set, not on your library: {String(p.documents)} short documents and {String(p.queries)} questions with known answers. It is small, so differences of a few points are noise.</p>
      <div className="overflow-x-auto"><table className="w-full text-left"><thead className="text-soft"><tr>{["Search method", "Right document first", "In the top 3", "MRR", "Typical time"].map((h) => <th key={h} className="pb-2 pr-6 font-medium">{h}</th>)}</tr></thead>
        <tbody className="tabular-nums">{Object.entries(data.retrieval.metrics).map(([k, v]) => <tr key={k} className="border-t border-line"><td className="py-2 pr-6">{k.replace("-384", "").replace("+", " + ")}</td><td className="pr-6">{percent(v["precision@1"])}</td><td className="pr-6">{percent(v["recall@3"])}</td><td className="pr-6">{v.mrr.toFixed(2)}</td><td>{ms(v.latency_p50_ms)}</td></tr>)}</tbody></table></div>
      {data.rag && <p className="mt-4 max-w-[80ch]">Full answers ({data.rag.params.mode}): {percent(data.rag.metrics.answer_correct)} contain the expected fact, {percent(data.rag.metrics.citation_correct)} of cited documents are right, and {percent(data.rag.metrics.refused_correctly)} of unanswerable questions are declined.</p>}
    </Panel>
  );
}

export default function Analytics() {
  const [days, setDays] = useState(30);
  const { data, error, isPending } = useQuery({ queryKey: ["analytics", days], queryFn: () => api.get<Data>(`/analytics?days=${days}`) });
  return (
    <Page title="Analytics" actions={<select aria-label="Period" className="field w-auto" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[7, 30, 90, 365].map((n) => <option key={n} value={n}>Last {n} days</option>)}</select>}>
      <Failure error={error} />{isPending && <Loading />}
      {data && <div className="grid gap-5 lg:grid-cols-2">
        <dl className="grid grid-cols-2 gap-5 glass rounded-2xl p-5 md:grid-cols-4 lg:col-span-2">{([["Questions and searches", String(data.search.queries)], ["Found an answer", percent(data.search.answered_rate)], ["Typical search time", ms(data.search.retrieval_p50_ms)], ["Slowest 5%", ms(data.search.retrieval_p95_ms)], ["Typical answer time", ms(data.search.chat_p50_ms)], ["Language model tokens", data.search.tokens.toLocaleString()], ["Language model cost", `$${data.search.cost_usd.toFixed(4)}`], ["Rated good / bad", `${data.feedback.positive} / ${data.feedback.negative}`]] as const).map(([k, v]) => <div key={k} className="flex flex-col-reverse justify-end"><dt className="text-soft">{k}</dt><dd className="font-display text-2xl font-semibold">{v}</dd></div>)}</dl>
        <Panel title="Documents in your library"><Plot><AreaChart data={data.series} margin={{ left: -18, right: 6, top: 6 }}><CartesianGrid stroke="#2f3c56" vertical={false} /><XAxis dataKey="day" tickFormatter={day} minTickGap={40} {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip labelFormatter={(d) => day(String(d))} {...tip} /><Area type="stepAfter" dataKey="documents" name="Documents" stroke={BLUE} strokeWidth={2} fill={BLUE} fillOpacity={0.18} isAnimationActive={false} /></AreaChart></Plot></Panel>
        <Panel title="Activity" aside={<Key items={[["Searches", BLUE], ["Questions", ORANGE]]} />}><Plot><BarChart data={data.series} margin={{ left: -18, right: 6, top: 6 }}><CartesianGrid stroke="#2f3c56" vertical={false} /><XAxis dataKey="day" tickFormatter={day} minTickGap={40} {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip labelFormatter={(d) => day(String(d))} {...tip} /><Bar dataKey="searches" name="Searches" stackId="a" fill={BLUE} stroke="#172033" maxBarSize={22} isAnimationActive={false} /><Bar dataKey="chats" name="Questions" stackId="a" fill={ORANGE} stroke="#172033" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} /></BarChart></Plot></Panel>
        <Panel title="Where search time goes">{data.search.stages.length ? <Plot height={Math.max(120, data.search.stages.length * 34 + 30)}><BarChart data={data.search.stages} layout="vertical" margin={{ left: 14, right: 40 }}><XAxis type="number" hide /><YAxis type="category" dataKey="name" width={70} {...axis} /><Tooltip formatter={(v) => `${v} ms`} {...tip} /><Bar dataKey="ms" name="Median" fill={BLUE} radius={[0, 4, 4, 0]} barSize={14} isAnimationActive={false} label={{ position: "right", fill: "#edf1f8", fontSize: 12, formatter: (v: unknown) => `${v} ms` }} /></BarChart></Plot> : <p className="text-soft">Search or ask something to see timings.</p>}</Panel>
        <Panel title="Kinds of files">{data.sources.length ? <Plot height={Math.max(120, data.sources.length * 34 + 30)}><BarChart data={data.sources.map((s) => ({ ...s, name: SOURCES[s.name] ?? s.name }))} layout="vertical" margin={{ left: 14, right: 40 }}><XAxis type="number" hide /><YAxis type="category" dataKey="name" width={78} {...axis} /><Tooltip {...tip} /><Bar dataKey="count" name="Documents" fill={BLUE} radius={[0, 4, 4, 0]} barSize={14} isAnimationActive={false} label={{ position: "right", fill: "#edf1f8", fontSize: 12 }} /></BarChart></Plot> : <p className="text-soft">Nothing added yet.</p>}</Panel>
        {data.search.unanswered.length > 0 && <Panel title="Questions your library couldn't answer" className="lg:col-span-2"><ul className="list-disc space-y-1 pl-5">{data.search.unanswered.map((q, i) => <li key={i}>{q}</li>)}</ul></Panel>}
        <Evaluation />
      </div>}
    </Page>
  );
}
