import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Icon, StatusGlyph } from "./icons";

// ---- status vocabulary ------------------------------------------------------------------------

const TONES: Record<string, string> = {
  critical: "crit", blocker: "crit", blocked: "crit", discontinued: "crit", not_supported: "crit", terminated: "crit", fail: "crit",
  high: "serious", remediate: "serious",
  medium: "warn", review: "warn", deprecated: "warn",
  low: "low",
  ready: "good", supported: "good", pass: "good", verified: "good", poweredon: "good",
  fits: "good", fits_with_warnings: "warn", does_not_fit: "crit", warn: "warn", fix_first: "serious",
  listed: "good", confirm: "warn", not_listed: "crit", hcl: "good",
  active: "good", partial: "warn", not_ready: "crit",
};

const LABELS: Record<string, string> = {
  not_supported: "Not supported", not_assessed: "Not assessed", blocked: "Blocked", blocker: "Blocker",
  remediate: "Remediate", review: "Review", ready: "Ready", poweredon: "Powered on", poweredoff: "Powered off",
  na: "N/A", open: "Open", pass: "Pass", fail: "Fail", warn: "Warning",
  fits: "Fits", fits_with_warnings: "Fits with warnings", does_not_fit: "Does not fit", fix_first: "Fix first",
  listed: "Listed", confirm: "Confirm with vendor", not_listed: "Not listed", no_match: "No HCL Match", hcl: "HCL",
  active: "Active", partial: "Partly ready", not_ready: "Not ready",
};

export const tone = (status: unknown) => TONES[String(status ?? "").toLowerCase()] ?? "neutral";
export const toneColor = (t: string) => `var(--${t === "neutral" ? "neutral" : t})`;
export const label = (status: unknown) => {
  const s = String(status ?? "");
  if (!s) return "–";
  return LABELS[s.toLowerCase()] ?? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
};

export function Badge({ status, text }: { status: unknown; text?: ReactNode }) {
  const t = tone(status);
  return (
    <span className={`badge ${t}`}>
      <StatusGlyph tone={t} />
      {text ?? label(status)}
    </span>
  );
}

// ---- layout primitives ------------------------------------------------------------------------

export function Card({ title, hint, actions, children, flush }: {
  title?: ReactNode; hint?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean;
}) {
  return (
    <section className="card">
      {(title || actions) && (
        <div className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {hint && <div className="hint">{hint}</div>}
          </div>
          {actions}
        </div>
      )}
      <div className={`card-body${flush ? " flush" : ""}`}>{children}</div>
    </section>
  );
}

export function Tile({ label: l, value, unit, foot, children }: {
  label: string; value: ReactNode; unit?: string; foot?: ReactNode; children?: ReactNode;
}) {
  return (
    <div className="tile">
      <div className="label">{l}</div>
      <div className="value">{value}{unit && <small> {unit}</small>}</div>
      {foot && <div className="foot">{foot}</div>}
      {children}
    </div>
  );
}

export function PageHead({ title, sub, children }: { title: ReactNode; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children && <div className="row no-print">{children}</div>}
    </header>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: {
  tabs: { key: T; label: string; count?: number | null }[]; value: T; onChange: (k: T) => void;
}) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={t.key === value} onClick={() => onChange(t.key)}>
          {t.label}
          {t.count != null && <span className="count">{t.count.toLocaleString("en-US")}</span>}
        </button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange, label: l }: {
  options: { key: T; label: string }[]; value: T; onChange: (k: T) => void; label?: string;
}) {
  return (
    <div className="seg" role="group" aria-label={l}>
      {options.map((o) => (
        <button key={o.key} aria-pressed={o.key === value} onClick={() => onChange(o.key)}>{o.label}</button>
      ))}
    </div>
  );
}

export function Banner({ kind = "info", children }: { kind?: "info" | "warn" | "crit"; children: ReactNode }) {
  return (
    <div className={`banner ${kind === "info" ? "" : kind}`} role={kind === "info" ? "note" : "alert"}>
      <StatusGlyph tone={kind === "info" ? "low" : kind} size={14} />
      <div>{children}</div>
    </div>
  );
}

export const Spinner = () => <span className="spinner" role="status" aria-label="Loading" />;

export function Loading({ what = "Loading" }: { what?: string }) {
  return <div className="empty"><Spinner /><div style={{ marginTop: 10 }}>{what}…</div></div>;
}

export function ErrorBox({ error }: { error: unknown }) {
  return <Banner kind="crit">{error instanceof Error ? error.message : "Something went wrong."}</Banner>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><h2>{title}</h2>{children}</div>;
}

export function Drawer({ title, sub, onClose, children }: { title: ReactNode; sub?: ReactNode; onClose: () => void; children: ReactNode }) {
  useEscape(onClose);
  return (
    <>
      <div className="drawer-scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head spread">
          <div style={{ minWidth: 0 }}>
            <h2 style={{ fontSize: 16, overflowWrap: "anywhere" }}>{title}</h2>
            {sub && <div className="sub">{sub}</div>}
          </div>
          <button className="btn ghost sm" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEscape(onClose);
  return (
    <>
      <div className="drawer-scrim" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="spread" style={{ marginBottom: 14 }}>
          <h2 style={{ fontSize: 16 }}>{title}</h2>
          <button className="btn ghost sm" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
        </div>
        {children}
      </div>
    </>
  );
}

export function useEscape(fn: () => void) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && fn();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fn]);
}

/** Popover anchored to its trigger; closes on outside click or Escape. */
export function Popover({ trigger, children, align = "left" }: {
  trigger: (open: boolean, toggle: () => void) => ReactNode; children: (close: () => void) => ReactNode; align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div ref={ref} style={{ position: "relative", display: "inline-block" }}>
      {trigger(open, () => setOpen((o) => !o))}
      {open && <div className="menu" style={align === "right" ? { right: 0 } : { left: 0 }}>{children(close)}</div>}
    </div>
  );
}

// ---- tooltip (one shared element, positioned at the pointer) ---------------------------------

type TipState = { x: number; y: number; content: ReactNode } | null;
const TipContext = createContext<(s: TipState) => void>(() => {});

export function TooltipHost({ children }: { children: ReactNode }) {
  const [tip, setTip] = useState<TipState>(null);
  const flip = tip && tip.x > window.innerWidth - 340;
  return (
    <TipContext.Provider value={setTip}>
      {children}
      {tip && (
        <div className="tooltip" role="tooltip"
          style={{ top: Math.min(tip.y + 14, window.innerHeight - 120), ...(flip ? { right: window.innerWidth - tip.x + 12 } : { left: tip.x + 12 }) }}>
          {tip.content}
        </div>
      )}
    </TipContext.Provider>
  );
}

/** Spread the result on any element to give it a pointer-following tooltip. */
export function useTip() {
  const set = useContext(TipContext);
  return useCallback((content: ReactNode) => ({
    onMouseMove: (e: { clientX: number; clientY: number }) => set({ x: e.clientX, y: e.clientY, content }),
    onMouseLeave: () => set(null),
  }), [set]);
}

export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

export function useStored<T>(key: string, initial: T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key);
      return raw ? (JSON.parse(raw) as T) : initial;
    } catch {
      return initial;
    }
  });
  const set = useCallback((v: T) => {
    setValue(v);
    try {
      localStorage.setItem(key, JSON.stringify(v));
    } catch {
      /* storage unavailable: keep in memory */
    }
  }, [key]);
  return [value, set];
}
