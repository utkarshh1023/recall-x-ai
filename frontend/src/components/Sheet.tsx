import { FileAudio, FileImage, FileSpreadsheet, FileText, Globe, StickyNote } from "lucide-react";
import { Link } from "react-router-dom";
import { ago, SOURCES } from "@/lib/text";
import type { Doc } from "@/lib/types";

const ICONS: Record<string, typeof FileText> = { audio: FileAudio, transcript: FileAudio, image: FileImage, csv: FileSpreadsheet, url: Globe, note: StickyNote };

/** A document drawn as the page it is, with its own first lines. Everything on paper belongs to the user;
 * everything on glass belongs to the app. */
export function Sheet({ doc, className = "" }: { doc: Doc; className?: string }) {
  const Icon = ICONS[doc.source_type] ?? FileText;
  const busy = doc.status === "queued" || doc.status === "processing";
  return (
    <Link to={`/app/library/${doc.id}`} className={`paper group flex h-56 flex-col overflow-hidden p-4 transition-transform duration-200 hover:-translate-y-1.5 hover:rotate-[.6deg] ${className}`}>
      <span className="line-clamp-2 shrink-0 font-display text-[1.02rem] font-semibold leading-snug">{doc.title}</span>
      <span className="relative mt-2 min-h-0 flex-1 overflow-hidden">
        {busy ? (
          <span className="block space-y-2 pt-1">
            {[90, 100, 72, 95, 60].map((w, i) => <span key={i} className="block h-2 rounded-sm bg-[#c9d1e0]" style={{ width: `${w}%` }}>
              <span className="block h-full rounded-sm bg-[#ffd166] transition-[width] duration-500" style={{ width: `${Math.max(0, Math.min(100, (doc.progress ?? 0) * 5 - i * 100))}%` }} /></span>)}
            <span className="paper-faint block pt-1 text-sm">Reading: {doc.stage ?? "waiting"}</span>
          </span>
        ) : doc.status === "failed" ? <span className="text-sm text-[#a3283b]">{doc.error}</span>
          : <span className="paper-faint block whitespace-pre-line break-words text-[.8rem] leading-[1.5]">{doc.excerpt}</span>}
        {!busy && <span className="absolute inset-x-0 bottom-0 h-8 bg-gradient-to-t from-[#e6ebf4]" />}
      </span>
      <span className="paper-faint mt-2 flex shrink-0 items-center gap-1.5 text-xs"><Icon size={13} aria-hidden />{SOURCES[doc.source_type]}<span className="ml-auto">{ago(doc.created_at)}</span></span>
    </Link>
  );
}
