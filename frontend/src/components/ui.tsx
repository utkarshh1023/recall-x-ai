import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ButtonHTMLAttributes, createContext, type ReactNode, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { evidence, matches } from "@/lib/text";

type Variant = "primary" | "quiet" | "ghost" | "danger";
const VARIANT: Record<Variant, string> = {
  primary: "btn-primary text-night font-semibold",
  quiet: "bg-white/[.07] text-ink hover:bg-white/[.13]",
  ghost: "text-soft hover:bg-raised hover:text-ink",
  danger: "bg-raised text-bad hover:bg-[#4a2a38]",
};

export function Button({ variant = "quiet", busy, className = "", children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy} aria-busy={busy}
      className={`inline-flex min-h-9 items-center justify-center gap-2 rounded-lg px-3.5 py-1.5 text-[.95rem] transition-colors disabled:opacity-50 ${VARIANT[variant]} ${className}`}>
      {children}
    </button>
  );
}

export const Panel = ({ title, aside, children, className = "" }: { title?: string; aside?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`glass min-w-0 rounded-2xl p-5 ${className}`}>
    {(title || aside) && <div className="mb-4 flex items-center justify-between gap-3">{title && <h2 className="text-lg">{title}</h2>}{aside}</div>}
    {children}
  </section>
);

export const Page = ({ title, intro, actions, children }: { title: string; intro?: string; actions?: ReactNode; children: ReactNode }) => (
  <div className="mx-auto w-full max-w-6xl px-5 py-8 md:px-8">
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div><h1 className="text-3xl">{title}</h1>{intro && <p className="mt-1.5 max-w-[62ch] text-soft">{intro}</p>}</div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
    {children}
  </div>
);

export const Empty = ({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-col items-start gap-3 py-10">
    <div aria-hidden className="mb-1 w-28 space-y-2">
      <div className="h-1.5 rounded bg-line" /><div className="h-3.5 w-20 rounded bg-marker/40" /><div className="h-1.5 w-24 rounded bg-line" />
    </div>
    <h3 className="text-xl">{title}</h3><p className="max-w-[56ch] text-soft">{children}</p>{action}
  </div>
);

export const Loading = ({ label = "Loading" }: { label?: string }) => (
  <p role="status" className="flex items-center gap-2.5 py-8 text-soft"><span className="h-3 w-10 animate-pulse rounded bg-marker/50" />{label}</p>
);
export const Failure = ({ error }: { error: Error | null }) => (error ? <p role="alert" className="rounded-lg bg-[#3a2233] px-3 py-2 text-bad">{error.message}</p> : null);

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return <div><label htmlFor={id} className="mb-1 block font-medium">{label}</label>{children(id)}{hint && <p className="mt-1 text-sm text-soft">{hint}</p>}</div>;
}

export function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-6 py-3">
      <span><span className="font-medium">{label}</span>{hint && <span className="block text-sm text-soft">{hint}</span>}</span>
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
      <span aria-hidden className="relative mt-0.5 h-6 w-11 shrink-0 rounded-full bg-line transition-colors peer-checked:bg-action peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-action after:absolute after:left-1 after:top-1 after:h-4 after:w-4 after:rounded-full after:bg-ink after:transition-transform peer-checked:after:translate-x-5 peer-checked:after:bg-night" />
    </label>
  );
}

export const Marked = ({ text, query }: { text: string; query: string }) =>
  <>{matches(text, query).map((p, i) => (p.hit ? <mark key={i} className="marked text-inherit">{p.text}</mark> : p.text))}</>;

export const Evidence = ({ text, sentences }: { text: string; sentences?: string[] }) =>
  <>{evidence(text, sentences).map((p, i) => (p.hit ? <mark key={i} className="marked text-inherit">{p.text}</mark> : p.text))}</>;

export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []); // the native element traps focus and handles Escape
  return (
    <dialog ref={ref} onClose={onClose} onClick={(e) => e.target === ref.current && ref.current?.close()} aria-label={title}
      className={`m-auto w-[calc(100%-2rem)] ${wide ? "max-w-3xl" : "max-w-lg"} glass rounded-2xl p-0 text-ink backdrop:bg-night/75 backdrop:backdrop-blur-sm`}>
      <div className="p-6">
        <div className="mb-4 flex items-start justify-between gap-4"><h2 className="text-xl">{title}</h2>
          <Button variant="ghost" aria-label="Close" onClick={() => ref.current?.close()} className="-mr-2 -mt-1 px-2"><X size={18} /></Button></div>
        {children}
      </div>
    </dialog>
  );
}

const Toasts = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(Toasts);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; text: string; bad: boolean }[]>([]);
  const next = useRef(0);
  const push = useCallback((text: string, bad = false) => {
    const id = next.current++;
    setItems((x) => [...x.slice(-2), { id, text, bad }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), bad ? 7000 : 3500);
  }, []);
  return (
    <Toasts value={push}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-20 z-50 flex flex-col items-center gap-2 md:bottom-6">
        <AnimatePresence>
          {items.map((t) => (
            <motion.p key={t.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
              className={`rounded-lg border border-line bg-raised px-4 py-2 shadow-xl shadow-black/40 ${t.bad ? "text-bad" : ""}`}>{t.text}</motion.p>
          ))}
        </AnimatePresence>
      </div>
    </Toasts>
  );
}
