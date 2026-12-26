export const time = (seconds: number) =>
  `${seconds >= 3600 ? `${Math.floor(seconds / 3600)}:` : ""}${String(Math.floor((seconds % 3600) / 60)).padStart(2, "0")}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

export function place(x: { page: number | null; heading: string; start_seconds: number | null }): string {
  return [x.page ? `page ${x.page}` : "", x.start_seconds !== null ? `at ${time(x.start_seconds)}` : "", x.heading].filter(Boolean).join(", ");
}

export function ago(iso: string): string {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 604800) return `${Math.floor(s / 86400)} d ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export const size = (bytes: number) => (bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1048576).toFixed(1)} MB`);

const STOP = new Set("a an and are as at be by did do does for from had has have how i in is it me my of on or our that the this to was we were what when where which who why will with you your about".split(" "));

/** Splits text into plain and matching parts, so matches can be marked without building HTML. */
export function matches(text: string, query: string): { text: string; hit: boolean }[] {
  const words = [...new Set(query.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [])].filter((w) => w.length > 2 && !STOP.has(w));
  if (!words.length) return [{ text, hit: false }];
  const stems = words.map((w) => (w.length > 5 ? w.slice(0, -2) : w));
  const pattern = new RegExp(`(?<![\\p{L}\\p{N}])((?:${stems.join("|")})[\\p{L}\\p{N}]*)`, "giu");
  return text.split(pattern).map((part, i) => ({ text: part, hit: i % 2 === 1 })).filter((p) => p.text);
}

/** Marks the sentences that back an answer inside their passage. */
export function evidence(text: string, sentences: string[] = []): { text: string; hit: boolean }[] {
  const ranges = sentences.map((s) => [text.indexOf(s), s.length]).filter(([at]) => at >= 0).sort((a, b) => a[0] - b[0]);
  const parts: { text: string; hit: boolean }[] = [];
  let at = 0;
  for (const [start, length] of ranges) {
    if (start < at) continue;
    parts.push({ text: text.slice(at, start), hit: false }, { text: text.slice(start, start + length), hit: true });
    at = start + length;
  }
  parts.push({ text: text.slice(at), hit: false });
  return parts.filter((p) => p.text);
}

/** Turns [2] into a link the Markdown renderer can show as a citation button. Code is left alone. */
export const linkCitations = (markdown: string) =>
  markdown.split(/(```[\s\S]*?```|`[^`]*`)/).map((p, i) => (i % 2 ? p : p.replace(/\[(\d+)\](?!\()/g, "[$1](#cite-$1)"))).join("");

export const SOURCES: Record<string, string> = { pdf: "PDF", docx: "Word", markdown: "Markdown", text: "Text", note: "Note", csv: "CSV", image: "Image", audio: "Recording", transcript: "Transcript", url: "Web page" };
