import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { linkCitations } from "@/lib/text";

/** Model output is untrusted: images and real links are never rendered, so a poisoned document cannot
 * make an answer send data to another site. Only our own citation markers become interactive. */
export function Answer({ text, active, onCite }: { text: string; active?: number | null; onCite: (n: number) => void }) {
  return (
    <div className="prose-answer max-w-[68ch]">
      <Markdown remarkPlugins={[remarkGfm]} components={{
        img: () => null,
        a: ({ href, children }) => {
          const n = Number(/^#cite-(\d+)$/.exec(href ?? "")?.[1]);
          if (!n) return <span>{children}</span>;
          return (
            <button type="button" onClick={() => onCite(n)} aria-label={`Show source ${n}`}
              className={`mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded px-1 align-[1px] text-xs font-bold transition-colors ${active === n ? "bg-marker text-night" : "bg-marker/20 text-marker hover:bg-marker/40"}`}>{n}</button>
          );
        },
      }}>{linkCitations(text)}</Markdown>
    </div>
  );
}
