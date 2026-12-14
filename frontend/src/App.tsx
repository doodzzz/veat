import { useQuery, useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect } from "react";
import { Navigate, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import { api, setUnauthorizedHandler } from "./api";
import { AppShell, ProjectShell } from "./components/Layout";
import { Loading } from "./components/ui";
import { Login } from "./pages/Login";
import { Projects } from "./pages/Projects";

// Project views are split into their own chunks and loaded on first visit.
const Overview = lazy(() => import("./pages/Overview"));
const Sources = lazy(() => import("./pages/Sources"));
const Topology = lazy(() => import("./pages/Topology"));
const ClusterDetail = lazy(() => import("./pages/ClusterDetail"));
const Inventory = lazy(() => import("./pages/Inventory"));
const Capacity = lazy(() => import("./pages/Capacity"));
const Compatibility = lazy(() => import("./pages/Compatibility"));
const Readiness = lazy(() => import("./pages/Readiness"));
const Converge = lazy(() => import("./pages/Converge"));
const Findings = lazy(() => import("./pages/Findings"));
const Sizing = lazy(() => import("./pages/Sizing"));
const ClusterRoles = lazy(() => import("./pages/ClusterRoles"));
const Networking = lazy(() => import("./pages/Networking"));
const Vcd = lazy(() => import("./pages/Vcd"));
const VcdTenant = lazy(() => import("./pages/Vcd").then((m) => ({ default: m.VcdTenant })));
const Supervisors = lazy(() => import("./pages/Supervisors"));
const CloudDirector = lazy(() => import("./pages/CloudDirector"));
const CloudOrg = lazy(() => import("./pages/CloudDirector").then((m) => ({ default: m.CloudOrg })));
const VcfOperations = lazy(() => import("./pages/VcfOperations"));
const Gpus = lazy(() => import("./pages/Gpus"));
const Report = lazy(() => import("./pages/Report"));
const AsBuilt = lazy(() => import("./pages/AsBuilt"));
const ProjectSettings = lazy(() => import("./pages/ProjectSettings"));
const System = lazy(() => import("./pages/System"));
const Cores = lazy(() => import("./pages/Cores"));
const Hcl = lazy(() => import("./pages/Hcl"));
const About = lazy(() => import("./pages/About"));
const MemoryTiering = lazy(() => import("./pages/MemoryTiering"));

export interface AuthState {
  setup_required: boolean;
  authenticated: boolean;
  min_password_length: number;
}

function RequireAuth() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["auth"], queryFn: () => api.get<AuthState>("/auth/state"), staleTime: 0 });
  useEffect(() => {
    setUnauthorizedHandler(() => {
      qc.setQueryData(["auth"], (s: AuthState | undefined) => (s ? { ...s, authenticated: false } : s));
      navigate("/login", { replace: true });
    });
  }, [qc, navigate]);
  if (isLoading || !data) return <Loading />;
  if (!data.authenticated) return <Navigate to="/login" replace />;
  return <Outlet />;
}

export function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<RequireAuth />}>
          <Route element={<AppShell />}>
            <Route path="/" element={<Navigate to="/projects" replace />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/cores" element={<Cores />} />
            <Route path="/system" element={<System />} />
            <Route path="/hcl" element={<Hcl />} />
            <Route path="/about" element={<About />} />
          </Route>
          <Route path="/p/:pid" element={<ProjectShell />}>
            <Route index element={<Navigate to="overview" replace />} />
            <Route path="overview" element={<Overview />} />
            <Route path="sources" element={<Sources />} />
            <Route path="topology" element={<Topology />} />
            <Route path="clusters/:sourceId/:cluster" element={<ClusterDetail />} />
            <Route path="inventory" element={<Inventory />} />
            <Route path="inventory/:entity" element={<Inventory />} />
            <Route path="capacity" element={<Capacity />} />
            <Route path="compatibility" element={<Compatibility />} />
            <Route path="readiness" element={<Readiness />} />
            <Route path="converge" element={<Converge />} />
            <Route path="findings" element={<Findings />} />
            <Route path="networking" element={<Networking />} />
            <Route path="vcd" element={<Vcd />} />
            <Route path="vcd/tenant/:name" element={<VcdTenant />} />
            <Route path="supervisors" element={<Supervisors />} />
            <Route path="cloud-director" element={<CloudDirector />} />
            <Route path="cloud-director/org/:sourceId/:name" element={<CloudOrg />} />
            <Route path="vcf-operations" element={<VcfOperations />} />
            <Route path="gpus" element={<Gpus />} />
            <Route path="memory-tiering" element={<MemoryTiering />} />
            <Route path="roles" element={<ClusterRoles />} />
            <Route path="sizing" element={<Sizing />} />
            <Route path="report" element={<Report />} />
            <Route path="as-built" element={<AsBuilt />} />
            <Route path="settings" element={<ProjectSettings />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/projects" replace />} />
      </Routes>
    </Suspense>
  );
}
