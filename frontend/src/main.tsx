import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Loading, ToastProvider } from "./components/ui";
import "./index.css";
import { ApiError } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import { Forgot, Login, Register, Reset } from "./pages/AuthPages";
import Landing from "./pages/Landing";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Assistant = lazy(() => import("./pages/Assistant"));
const Search = lazy(() => import("./pages/Search"));
const Library = lazy(() => import("./pages/Library"));
const DocumentPage = lazy(() => import("./pages/DocumentPage"));
const Memories = lazy(() => import("./pages/Memories"));
const Graph = lazy(() => import("./pages/Graph"));
const Workbench = lazy(() => import("./pages/Workbench"));
const Analytics = lazy(() => import("./pages/Analytics"));
const Settings = lazy(() => import("./pages/Settings"));

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 10_000, retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500) } },
});

function Private() {
  const { user, ready } = useAuth();
  const location = useLocation();
  if (!ready) return <div className="px-8"><Loading label="Opening your library" /></div>;
  return user ? <Outlet /> : <Navigate to="/login" replace state={{ from: location.pathname }} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="user">
        <BrowserRouter>
          <AuthProvider>
            <ToastProvider>
              <Suspense fallback={<div className="px-8"><Loading /></div>}>
                <Routes>
                  <Route path="/" element={<Landing />} />
                  <Route path="/login" element={<Login />} />
                  <Route path="/register" element={<Register />} />
                  <Route path="/forgot-password" element={<Forgot />} />
                  <Route path="/reset-password" element={<Reset />} />
                  <Route element={<Private />}>
                    <Route path="/app" element={<Layout />}>
                      <Route index element={<Dashboard />} />
                      <Route path="assistant/:id?" element={<Assistant />} />
                      <Route path="search" element={<Search />} />
                      <Route path="library" element={<Library />} />
                      <Route path="library/:id" element={<DocumentPage />} />
                      <Route path="memories" element={<Memories />} />
                      <Route path="graph" element={<Graph />} />
                      <Route path="workbench" element={<Workbench />} />
                      <Route path="analytics" element={<Analytics />} />
                      <Route path="settings" element={<Settings />} />
                    </Route>
                  </Route>
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Suspense>
            </ToastProvider>
          </AuthProvider>
        </BrowserRouter>
      </MotionConfig>
    </QueryClientProvider>
  </StrictMode>,
);
