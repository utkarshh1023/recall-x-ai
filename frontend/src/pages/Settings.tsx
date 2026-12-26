import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Dialog, Failure, Field, Loading, Page, Panel, Toggle, useToast } from "@/components/ui";
import { api, setToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { User } from "@/lib/types";

interface Data {
  preferences: { use_memories_in_chat: boolean; save_search_history: boolean; history_retention_days: number };
  model: { provider: string; model: string; is_default: boolean }; providers: string[]; embedding_model: string; reranker_model: string;
}
const PROVIDER: Record<string, string> = { extractive: "No language model (quotes only)", ollama: "Ollama, on this computer", openai_compatible: "Hosted model (configured on the server)" };
const form = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); return Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>; };

export default function Settings() {
  const { user, setUser, signOut } = useAuth();
  const cache = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [closing, setClosing] = useState(false);
  const [provider, setProvider] = useState<string | null>(null);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<Data>("/settings") });
  const store = (d: Data) => { cache.setQueryData(["settings"], d); toast("Saved"); };
  const prefs = useMutation({ mutationFn: (b: Partial<Data["preferences"]>) => api.patch<Data>("/settings", b), onSuccess: store, onError: (e) => toast(e.message, true) });
  const model = useMutation({ mutationFn: (b: object) => api.put<Data>("/settings/model", b), onSuccess: store });
  const profile = useMutation({ mutationFn: (b: object) => api.patch<User>("/account", b), onSuccess: (u) => { setUser(u); toast("Saved"); } });
  const password = useMutation({ mutationFn: (b: object) => api.post<{ access_token: string }>("/auth/password/change", b), onSuccess: (r) => { setToken(r.access_token); toast("Password changed. Other devices are signed out."); } });
  const forget = useMutation({ mutationFn: () => api.delete("/search/history"), onSuccess: () => { cache.invalidateQueries({ queryKey: ["search-history"] }); toast("Search history cleared"); } });
  const remove = useMutation({ mutationFn: (b: object) => api.post("/account/delete", b), onSuccess: async () => { await signOut(); navigate("/"); } });
  const p = settings.data?.preferences, chosen = provider ?? settings.data?.model.provider ?? "extractive";
  return (
    <Page title="Settings">
      <Failure error={settings.error} />{settings.isPending && <Loading />}
      {settings.data && p && <div className="grid items-start gap-5 lg:grid-cols-2">
        <Panel title="Language model"><form className="space-y-4" onSubmit={(e) => model.mutate({ provider: chosen, model: form(e).model ?? "" })}>
          <Field label="Answers are written by">{(id) => <select id={id} className="field" value={chosen} onChange={(e) => setProvider(e.target.value)}>{settings.data.providers.map((x) => <option key={x} value={x}>{PROVIDER[x]}</option>)}</select>}</Field>
          {chosen !== "extractive" && <Field label="Model name" hint={chosen === "ollama" ? "It must be installed first, for example: ollama pull llama3.2:3b" : "Your questions and the matching passages are sent to this provider."}>{(id) => <input id={id} name="model" className="field" required defaultValue={settings.data.model.model} />}</Field>}
          <Failure error={model.error} /><Button type="submit" busy={model.isPending}>Save model</Button></form>
          <p className="mt-5 border-t border-line pt-4 text-sm text-soft">Search uses {settings.data.embedding_model} and {settings.data.reranker_model}, always on this server.</p></Panel>
        <Panel title="Memory and privacy"><div className="-my-2 divide-y divide-line">
          <Toggle label="Use memories in answers" checked={p.use_memories_in_chat} onChange={(v) => prefs.mutate({ use_memories_in_chat: v })} />
          <Toggle label="Keep search history" hint="Also powers the analytics page." checked={p.save_search_history} onChange={(v) => prefs.mutate({ save_search_history: v })} />
          <div className="py-3"><Field label="Delete history and conversations after" hint="Documents and memories are never deleted automatically.">{(id) => <select id={id} className="field" value={p.history_retention_days} onChange={(e) => prefs.mutate({ history_retention_days: Number(e.target.value) })}>{[[0, "Never"], [30, "30 days"], [90, "90 days"], [365, "1 year"]].map(([n, l]) => <option key={n} value={n}>{l}</option>)}</select>}</Field></div>
          <div className="flex flex-wrap gap-2 py-3"><Button busy={forget.isPending} onClick={() => forget.mutate()}>Clear search history</Button><Button onClick={() => api.download("/account/export", "recallx-export.json").catch((e) => toast(e.message, true))}>Export my data</Button></div></div></Panel>
        <Panel title="Account"><form className="space-y-4" onSubmit={(e) => profile.mutate(form(e))}><Field label="Name">{(id) => <input id={id} name="name" className="field" required maxLength={120} defaultValue={user?.name} />}</Field><p className="text-soft">{user?.email}</p><Failure error={profile.error} /><Button type="submit" busy={profile.isPending}>Save name</Button></form>
          <div className="mt-6 border-t border-line pt-5"><Button variant="danger" onClick={() => setClosing(true)}>Delete account</Button></div></Panel>
        <Panel title="Password"><form className="space-y-4" onSubmit={(e) => { const f = e.currentTarget; password.mutate(form(e), { onSuccess: () => f.reset() }); }}>
          <Field label="Current password">{(id) => <input id={id} name="current_password" type="password" autoComplete="current-password" required className="field" />}</Field><Field label="New password" hint="At least 10 characters.">{(id) => <input id={id} name="new_password" type="password" autoComplete="new-password" minLength={10} required className="field" />}</Field>
          <Failure error={password.error} /><Button type="submit" busy={password.isPending}>Change password</Button></form></Panel>
      </div>}
      {closing && <Dialog title="Delete your account?" onClose={() => setClosing(false)}><form className="space-y-4" onSubmit={(e) => remove.mutate(form(e))}><p>All documents, memories, conversations and files are erased. This cannot be undone. Export your data first if you want a copy.</p>
        <Field label="Confirm with your password">{(id) => <input id={id} name="password" type="password" autoComplete="current-password" required className="field" />}</Field><Failure error={remove.error} /><Button type="submit" variant="danger" busy={remove.isPending}>Delete everything</Button></form></Dialog>}
    </Page>
  );
}
