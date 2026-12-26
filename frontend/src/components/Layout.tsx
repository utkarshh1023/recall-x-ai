import { BarChart3, Brain, Files, FlaskConical, LayoutDashboard, LogOut, MessageSquareText, Plus, Search, Settings, Waypoints } from "lucide-react";
import { createContext, type DragEvent, useContext, useRef, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import { AddDialog } from "./AddDialog";

const NAV = [
  ["/app", LayoutDashboard, "Overview"], ["/app/assistant", MessageSquareText, "Ask"], ["/app/library", Files, "Library"], ["/app/search", Search, "Search"],
  ["/app/memories", Brain, "Memories"], ["/app/graph", Waypoints, "Graph"], ["/app/workbench", FlaskConical, "Agents"], ["/app/analytics", BarChart3, "Analytics"],
  ["/app/settings", Settings, "Settings"],
] as const;

export const Logo = () => (
  <span className="flex items-center gap-2.5 font-display text-lg font-semibold tracking-tight"><img src="/icon.svg" alt="" width={28} height={28} />RecallX</span>
);

const Adding = createContext<() => void>(() => {});
/** Opens the "Add to your library" dialog from anywhere in the app. */
export const useAdd = () => useContext(Adding);

export function Layout() {
  const { user, signOut } = useAuth();
  const [adding, setAdding] = useState<File[] | null>(null);
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const files = (e: DragEvent) => e.dataTransfer.types.includes("Files");
  const open = () => setAdding([]);
  return (
    <Adding value={open}>
      <div className="min-h-dvh md:grid md:grid-cols-[14rem_1fr]"
        onDragEnter={(e) => { if (files(e) && !adding) { depth.current++; setOver(true); } }}
        onDragLeave={(e) => { if (files(e) && !adding && --depth.current <= 0) { depth.current = 0; setOver(false); } }}
        onDragOver={(e) => { if (files(e)) e.preventDefault(); }}
        onDrop={(e) => { if (adding || !files(e)) return; e.preventDefault(); depth.current = 0; setOver(false); if (e.dataTransfer.files.length) setAdding([...e.dataTransfer.files]); }}>
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-action focus:p-2 focus:text-night">Skip to content</a>
        <aside className="fixed inset-x-0 bottom-0 z-30 border-t border-white/10 bg-night/80 backdrop-blur-xl md:sticky md:top-0 md:h-dvh md:border-r md:border-t-0 md:bg-white/[.025]">
          <div className="flex h-full flex-col md:p-4">
            <div className="mb-6 hidden px-2 pt-1 md:block"><Logo /></div>
            <button type="button" onClick={open} className="btn-primary mb-5 hidden items-center justify-center gap-2 rounded-xl py-2.5 font-semibold text-night md:flex"><Plus size={18} aria-hidden />Add files</button>
            <nav aria-label="Main" className="flex overflow-x-auto md:flex-col md:gap-0.5">
              {NAV.map(([to, Icon, label]) => (
                <NavLink key={to} to={to} end={to === "/app"} className={({ isActive }) =>
                  `flex min-w-[4.6rem] flex-col items-center gap-1 px-2 py-2.5 text-xs transition-colors md:flex-row md:gap-3 md:rounded-xl md:px-3 md:py-2.5 md:text-[.95rem] ${isActive ? "text-ink md:bg-white/10 md:font-medium [&>svg]:text-action" : "text-soft hover:text-ink md:hover:bg-white/5"}`}>
                  <Icon size={18} aria-hidden />{label}
                </NavLink>
              ))}
            </nav>
            <div className="mt-auto hidden items-center gap-3 border-t border-white/10 px-1 pt-4 md:flex">
              <span aria-hidden className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#8ab8ff] to-[#6a5fd0] font-display font-semibold text-night">{user?.name[0]?.toUpperCase()}</span>
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{user?.name}</span><span className="block truncate text-sm text-soft">{user?.email}</span></span>
              <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out" className="rounded-lg p-2 text-soft hover:bg-white/10 hover:text-ink"><LogOut size={17} /></button>
            </div>
          </div>
        </aside>
        <main id="main" className="min-w-0 pb-20 md:pb-0"><Outlet /></main>
        {over && <div className="pointer-events-none fixed inset-3 z-40 grid place-items-center rounded-3xl border-2 border-dashed border-action bg-night/80 backdrop-blur-sm"><p className="font-display text-3xl font-semibold">Drop to add to your library</p></div>}
        {adding && <AddDialog dropped={adding} onClose={() => setAdding(null)} />}
      </div>
    </Adding>
  );
}
