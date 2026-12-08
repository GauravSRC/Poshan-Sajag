import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Fragment, Suspense, lazy, useEffect, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { DemoTour } from "../components/DemoTour";
import { Spinner } from "../components/ui";
import type { Role } from "../lib/api/types";
import { I18nProvider } from "../lib/i18n/i18n";
import { initSync } from "../lib/offline/sync";
import { HOME, useSession } from "../lib/session";
import { Login } from "../features/login/Login";
import { WorkerLayout } from "./WorkerLayout";
import { Today } from "../features/aww/Today";
import { ChildCardPage } from "../features/aww/ChildCard";
import { Measure } from "../features/aww/Measure";
import { Followups } from "../features/aww/Followups";
import { Settings } from "../features/aww/Settings";

// Supervisor, CDPO and ANM screens are lazy-loaded so the worker's first load stays small.
const OfficeLayout = lazy(() => import("./OfficeLayout"));
const SectorDashboard = lazy(() => import("../features/supervisor/SectorDashboard"));
const Escalations = lazy(() => import("../features/supervisor/Escalations"));
const LinkageReview = lazy(() => import("../features/supervisor/LinkageReview"));
const AwcDetail = lazy(() => import("../features/supervisor/AwcDetail"));
const BlockDashboard = lazy(() => import("../features/cdpo/BlockDashboard"));
const Equity = lazy(() => import("../features/cdpo/Equity"));
const IntegrityPanel = lazy(() => import("../features/supervisor/IntegrityPanel"));
const Handoffs = lazy(() => import("../features/supervisor/Handoffs"));
const JudgeLayout = lazy(() => import("../features/judge/common"));
const Evidence = lazy(() => import("../features/judge/Evidence"));
const Impact = lazy(() => import("../features/judge/Impact"));
const ResponsibleAI = lazy(() => import("../features/judge/ResponsibleAI"));
const Architecture = lazy(() => import("../features/judge/Architecture"));

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false, networkMode: "always" } },
});

function Guard({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const s = useSession();
  const loc = useLocation();
  if (!s) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (!roles.includes(s.user.role)) return <Navigate to={HOME[s.user.role]} replace />;
  return <>{children}</>;
}

/** Remount per child: a half-entered reading must never carry over to another child's screen. */
function PerChild({ children }: { children: ReactNode }) {
  return <Fragment key={useParams().id}>{children}</Fragment>;
}

function Home() {
  const s = useSession();
  return <Navigate to={s ? HOME[s.user.role] : "/login"} replace />;
}

const OFFICE: Role[] = ["supervisor", "cdpo", "admin", "anm"];
const lazyPage = (node: ReactNode) => <Suspense fallback={<Spinner />}>{node}</Suspense>;

export function App() {
  useEffect(() => { void initSync(); }, []);
  return (
    <I18nProvider>
      <QueryClientProvider client={qc}>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route element={<Guard roles={["aww"]}><WorkerLayout /></Guard>}>
              <Route path="/today" element={<Today />} />
              <Route path="/followups" element={<Followups />} />
              <Route path="/settings" element={<Settings />} />
              <Route path="/review" element={lazyPage(<IntegrityPanel />)} />
            </Route>
            <Route element={<Guard roles={["aww", "supervisor", "cdpo", "admin"]}><WorkerLayout back /></Guard>}>
              <Route path="/child/:id" element={<ChildCardPage />} />
              <Route path="/child/:id/measure" element={<PerChild><Measure /></PerChild>} />
            </Route>
            <Route element={<Guard roles={OFFICE}>{lazyPage(<OfficeLayout />)}</Guard>}>
              <Route path="/sector" element={lazyPage(<SectorDashboard />)} />
              <Route path="/sector/escalations" element={lazyPage(<Escalations />)} />
              <Route path="/sector/linkage" element={lazyPage(<LinkageReview />)} />
              <Route path="/awc/:awc" element={lazyPage(<AwcDetail />)} />
              <Route path="/block" element={lazyPage(<BlockDashboard />)} />
              <Route path="/block/equity" element={lazyPage(<Equity />)} />
              <Route path="/handoffs" element={lazyPage(<Handoffs />)} />
              <Route path="/sector/integrity" element={lazyPage(<IntegrityPanel />)} />
            </Route>
            <Route element={lazyPage(<JudgeLayout />)}>
              <Route path="/evidence" element={lazyPage(<Evidence />)} />
              <Route path="/impact" element={lazyPage(<Impact />)} />
              <Route path="/responsible-ai" element={lazyPage(<ResponsibleAI />)} />
              <Route path="/architecture" element={lazyPage(<Architecture />)} />
            </Route>
            <Route path="*" element={<Home />} />
          </Routes>
          <DemoTour />
        </BrowserRouter>
      </QueryClientProvider>
    </I18nProvider>
  );
}
