import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { type DragEvent, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Doc } from "@/lib/types";
import { Button, Dialog, Failure, Field, useToast } from "./ui";

const ACCEPT = ".pdf,.docx,.txt,.md,.markdown,.csv,.png,.jpg,.jpeg,.webp,.wav,.mp3,.m4a,.ogg,.flac,.vtt,.srt";
type Tab = "files" | "note" | "url";
interface Result { file_name: string; document: Doc | null; error: string | null }

export function AddDialog({ onClose, dropped }: { onClose: () => void; dropped?: File[] }) {
  const [tab, setTab] = useState<Tab>("files");
  const [over, setOver] = useState(false);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [url, setUrl] = useState("");
  const [rejected, setRejected] = useState<Result[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const cache = useQueryClient();
  const toast = useToast();
  const done = () => { cache.invalidateQueries({ queryKey: ["documents"] }); cache.invalidateQueries({ queryKey: ["dashboard"] }); };

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      const results: Result[] = [];
      for (let i = 0; i < files.length; i += 10) { // small batches keep one request well under the size limit
        const form = new FormData();
        files.slice(i, i + 10).forEach((f) => form.append("files", f));
        results.push(...await api.post<Result[]>("/documents/upload", form));
      }
      return results;
    },
    onSuccess: (results) => {
      done();
      const bad = results.filter((r) => r.error), known = results.filter((r) => r.document?.duplicate).length;
      const added = results.length - bad.length - known;
      setRejected(bad);
      toast([added && `${added} added`, known && `${known} already in your library`, bad.length && `${bad.length} not accepted`].filter(Boolean).join(", "), !added && !known);
      if (!bad.length) onClose();
    },
  });
  const one = useMutation({
    mutationFn: () => (tab === "note" ? api.post<Doc>("/documents/note", { title, content }) : api.post<Doc>("/documents/url", { url })),
    onSuccess: (d) => { done(); toast(d.duplicate ? "Already in your library" : "Added. Reading it now."); onClose(); },
  });
  const samples = useMutation({
    mutationFn: () => api.post<{ added: number }>("/documents/samples"),
    onSuccess: (r) => { done(); toast(r.added ? `${r.added} sample files added` : "The sample files are already here"); onClose(); },
  });
  const sent = useRef(false);
  useEffect(() => { if (dropped?.length && !sent.current) { sent.current = true; upload.mutate(dropped); } }, [dropped]);
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) upload.mutate([...e.dataTransfer.files]); };

  return (
    <Dialog title="Add to your library" onClose={onClose}>
      <div role="tablist" className="mb-5 flex gap-1">
        {(["files", "note", "url"] as Tab[]).map((t) => (
          <button key={t} role="tab" type="button" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`rounded-lg px-3 py-1.5 ${tab === t ? "bg-raised" : "text-soft hover:text-ink"}`}>{{ files: "Files", note: "Write a note", url: "Web page" }[t]}</button>
        ))}
      </div>
      {tab === "files" ? (
        <div className="space-y-4">
          <button type="button" onClick={() => input.current?.click()} disabled={upload.isPending} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
            className={`flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-10 transition-colors ${over ? "border-action bg-raised" : "border-line hover:border-soft"}`}>
            <FileUp className="text-soft" aria-hidden /><span className="font-medium">{upload.isPending ? "Uploading" : "Drop files here, or choose them"}</span>
            <span className="text-center text-sm text-soft">PDF, Word, text, Markdown, CSV, images, recordings, subtitles</span>
          </button>
          <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => { if (e.target.files?.length) upload.mutate([...e.target.files]); e.target.value = ""; }} />
          {rejected.length > 0 && <ul className="space-y-1">{rejected.map((r) => <li key={r.file_name} className="text-bad">{r.file_name}: {r.error}</li>)}</ul>}
          <Failure error={upload.error ?? samples.error} />
          <p className="text-soft">Just looking around? <button type="button" disabled={samples.isPending} onClick={() => samples.mutate()} className="text-action underline-offset-4 hover:underline">{samples.isPending ? "Adding sample files" : "Add 34 sample files"}</button></p>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); one.mutate(); }}>
          {tab === "note" ? <>
            <Field label="Title">{(id) => <input id={id} className="field" required maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
            <Field label="Note" hint="Markdown headings help RecallX cite the right section.">{(id) => <textarea id={id} className="field min-h-48" required value={content} onChange={(e) => setContent(e.target.value)} />}</Field>
          </> : <Field label="Address" hint="Public articles only. RecallX saves the text, not the page.">{(id) => <input id={id} type="url" className="field" required placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />}</Field>}
          <Failure error={one.error} />
          <Button type="submit" variant="primary" busy={one.isPending}>{tab === "note" ? "Save note" : "Import page"}</Button>
        </form>
      )}
    </Dialog>
  );
}
