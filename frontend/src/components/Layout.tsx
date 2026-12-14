import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import type { Project } from "../api";
import { useProject } from "../hooks";
import { presentSources, sourceOf } from "../sources";
import { Icon } from "./icons";
import { Empty, ErrorBox, Loading } from "./ui";

type Theme = "auto" | "light" | "dark";

const darkQuery = () => window.matchMedia?.("(prefers-color-scheme: dark)");

function readTheme(): Theme {
  try {
    const t = localStorage.getItem("veat.theme");
    return t === "light" || t === "dark" ? t : "auto";
  } catch {
    return "auto";
  }
}

function useTheme(): { theme: Theme; dark: boolean; set: (t: Theme) => void } {
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [systemDark, setSystemDark] = useState(() => Boolean(darkQuery()?.matches));
  useEffect(() => {
    if (theme === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("veat.theme", theme);
    } catch {
      /* private window: the choice lasts for this page only */
    }
  }, [theme]);
  useEffect(() => {
    const q = darkQuery();
    if (!q) return;
    const on = () => setSystemDark(q.matches);
    q.addEventListener("change", on);
    return () => q.removeEventListener("change", on);
  }, []);
  return { theme, dark: theme === "dark" || (theme === "auto" && systemDark), set: setTheme };
}

export function useVersion(): string {
  const { data } = useQuery({ queryKey: ["health"], queryFn: () => api.get<{ version: string }>("/health"), staleTime: Infinity });
  return data?.version ?? "";
}

function UserMenu({ theme, setTheme }: { theme: Theme; setTheme: (t: Theme) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const version = useVersion();
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const logout = async () => {
    await api.post("/auth/logout");
    qc.clear();
    navigate("/login", { replace: true });
  };
  return (
    <div className="user-menu" ref={ref}>
      <button className="h-btn" type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="user" />
        <span>admin</span>
        <Icon name="down" size={12} />
      </button>
      {open && (
        <div className="menu" role="menu">
          <div className="who"><b>admin</b>Administrator{version && ` · VEAT ${version}`}</div>
          <Link className="mi" role="menuitem" to="/system" onClick={() => setOpen(false)}><Icon name="gear" />System</Link>
          <div className="mi-label">Theme</div>
          {(["auto", "light", "dark"] as const).map((t) => (
            <button key={t} className="mi" role="menuitemradio" aria-checked={theme === t} type="button" onClick={() => setTheme(t)}>
              <Icon name={t === "dark" ? "moon" : t === "light" ? "sun" : "monitor"} />
              {t === "auto" ? "Match the browser" : t === "light" ? "Light" : "Dark"}
              {theme === t && <Icon name="check" className="tick" />}
            </button>
          ))}
          <div className="mi-sep" />
          <Link className="mi" role="menuitem" to="/about" onClick={() => setOpen(false)}><Icon name="about" />About</Link>
          <a className="mi" role="menuitem" href="/LICENSES.txt" target="_blank" rel="noopener"><Icon name="file" />Third-party licences</a>
          <button className="mi" role="menuitem" type="button" onClick={() => void logout()}><Icon name="logout" />Sign out</button>
        </div>
      )}
    </div>
  );
}

function Header() {
  const { theme, dark, set } = useTheme();
  const version = useVersion();
  return (
    <header className="app-header">
      <Link to="/projects" className="brand">
        <img src="/favicon.svg" alt="" />
        <span>VEAT</span>
        {version && <span className="ver">{version}</span>}
      </Link>
      <span className="spacer" />
      <button className="h-btn" type="button" title={dark ? "Switch to the light theme" : "Switch to the dark theme"}
        aria-label={dark ? "Switch to the light theme" : "Switch to the dark theme"} onClick={() => set(dark ? "light" : "dark")}>
        <Icon name={dark ? "sun" : "moon"} />
      </button>
      <span className="h-sep" />
      <UserMenu theme={theme} setTheme={set} />
    </header>
  );
}

function Item({ to, icon, children, count, bad }: { to: string; icon: string; children: ReactNode; count?: number; bad?: boolean }) {
  return (
    <NavLink to={to} className={({ isActive }) => `item${isActive ? " active" : ""}`}>
      <Icon name={icon} />
      <span>{children}</span>
      {count !== undefined && count > 0 && <span className={`count${bad ? " bad" : ""}`}>{count.toLocaleString("en-US")}</span>}
    </NavLink>
  );
}

/** Inventory with one sub-menu entry per data source in the project; open while an inventory page is shown. */
function InventoryNav({ project }: { project: Project }) {
  const base = `/p/${project.id}`;
  const { pathname } = useLocation();
  const m = pathname.match(/\/inventory(?:\/([^/]+))?/);
  const here = Boolean(m);
  const [open, setOpen] = useState(here);
  useEffect(() => {
    if (here) setOpen(true);
  }, [here]);
  const sources = presentSources(project.stats);
  const named = here ? sourceOf(m?.[1]) : null;
  const current = named && !sources.some((s) => s.kind === named) ? sources[0]?.kind : named;
  return (
    <>
      <div className="item-row">
        <NavLink to={`${base}/inventory`} className={({ isActive }) => `item${isActive ? (sources.length ? " open" : " active") : ""}`}>
          <Icon name="table" />
          <span>Inventory</span>
        </NavLink>
        {sources.length > 0 && (
          <button type="button" className="item-toggle" aria-expanded={open} aria-label={open ? "Hide the data sources" : "Show the data sources"}
            title={open ? "Hide the data sources" : "Show the data sources"} onClick={() => setOpen(!open)}>
            <Icon name={open ? "down" : "right"} size={12} />
          </button>
        )}
      </div>
      {open && sources.map((s) => (
        <Link key={s.kind} to={`${base}/inventory/${s.first}`} className={`item sub${current === s.kind ? " active" : ""}`}
          aria-current={current === s.kind ? "page" : undefined}>
          <span>{s.label}</span>
        </Link>
      ))}
    </>
  );
}

export function AppShell() {
  return (
    <div className="shell">
      <Header />
      <nav className="nav" aria-label="Main">
        <div className="nav-section">Workspace</div>
        <Item to="/projects" icon="folder">Projects</Item>
        <Item to="/cores" icon="chip">Core calculation</Item>
        <div className="nav-section">Administration</div>
        <Item to="/system" icon="gear">System</Item>
        <Item to="/hcl" icon="certificate">Update HCL</Item>
        <Item to="/about" icon="about">About</Item>
      </nav>
      <main className="main"><Suspense fallback={<Loading />}><Outlet /></Suspense></main>
    </div>
  );
}

export function ProjectShell() {
  const { data: project, error, isLoading } = useProject();
  const base = project ? `/p/${project.id}` : "";
  const hasData = Boolean(project?.stats.sources);
  return (
    <div className="shell">
      <Header />
      <nav className="nav" aria-label="Project">
        {project && (
          <>
            <div className="nav-project">
              <div className="label">Project</div>
              <div className="name">{project.name}</div>
              {project.customer && <div className="customer">{project.customer}</div>}
            </div>
            <Item to={`${base}/overview`} icon="dashboard">Overview</Item>
            <Item to={`${base}/sources`} icon="upload">Data sources</Item>
            {hasData && (
              <>
                <div className="nav-section">Explore</div>
                <Item to={`${base}/topology`} icon="topology">Topology</Item>
                <InventoryNav project={project} />
                {Boolean(project.stats.supervisors || project.stats.vpcs) && (
                  <Item to={`${base}/supervisors`} icon="namespace">Supervisors & VPCs</Item>
                )}
                {Boolean(project.stats.vcd_sites) && (
                  <Item to={`${base}/cloud-director`} icon="cloud">Cloud Director</Item>
                )}
                {Boolean(project.stats.vcfops_sites) && (
                  <Item to={`${base}/vcf-operations`} icon="vmw-app">VCF Operations</Item>
                )}
                {Boolean(project.stats.gpus || project.stats.vm_gpus) && (
                  <Item to={`${base}/gpus`} icon="gpu">GPUs</Item>
                )}
                <Item to={`${base}/memory-tiering`} icon="memory">Memory tiering</Item>
                <div className="nav-section">Analyse</div>
                <Item to={`${base}/capacity`} icon="gauge">Capacity</Item>
                <Item to={`${base}/compatibility`} icon="chip">Compatibility</Item>
                <Item to={`${base}/readiness`} icon="shield" count={project.stats.vcf_blockers} bad>VCF 9.1 readiness</Item>
                <Item to={`${base}/converge`} icon="merge">VCF 9.1 import & convergence</Item>
                <Item to={`${base}/findings`} icon="alert" count={project.stats.high_findings}>Health findings</Item>
                <Item to={`${base}/networking`} icon="network">Networking</Item>
                {project.settings.vcd_enabled && !project.stats.vcd_sites && <Item to={`${base}/vcd`} icon="cloud">VCD tenants</Item>}
                <div className="nav-section">Plan</div>
                <Item to={`${base}/roles`} icon="tag">Cluster roles</Item>
                <Item to={`${base}/sizing`} icon="calc">Sizing</Item>
                <Item to={`${base}/report`} icon="file">Report</Item>
                <Item to={`${base}/as-built`} icon="library">As-built</Item>
              </>
            )}
            <div className="nav-section">Project</div>
            <Item to={`${base}/settings`} icon="gear">Settings</Item>
            <Item to="/projects" icon="folder">All projects</Item>
            <Item to="/cores" icon="chip">Core calculation</Item>
          </>
        )}
      </nav>
      <main className="main">
        {isLoading ? <Loading /> : error ? (
          <div className="page"><ErrorBox error={error} /><Empty title="Project unavailable"><Link to="/projects">Back to projects</Link></Empty></div>
        ) : <Suspense fallback={<Loading />}><Outlet /></Suspense>}
      </main>
    </div>
  );
}

/** Wrapper for project pages that need imported data. */
export function NeedsData({ children }: { children: ReactNode }) {
  const { data: project } = useProject();
  if (project && !project.stats.sources) {
    return (
      <div className="page">
        <Empty title="No data in this project yet">
          <p style={{ marginBottom: 14 }}>Import an RVTools or VEAT Collector export (vCenter, Cloud Director, VCF Operations or an as-built source) to start the analysis.</p>
          <Link className="btn primary" to={`/p/${project.id}/sources`}><Icon name="upload" /> Import RVTools</Link>
        </Empty>
      </div>
    );
  }
  return <>{children}</>;
}
