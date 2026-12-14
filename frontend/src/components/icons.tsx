import { SHAPES } from "./clarityShapes";

// Clarity (VCF Operations) icon shapes, drawn inline so the appliance needs no icon font or CDN.
// VEAT's names map onto Clarity shape names; `rotate` turns the one "angle" shape into chevrons.
const ALIAS: Record<string, { shape: string; rotate?: number }> = {
  dashboard: { shape: "dashboard" }, upload: { shape: "upload" }, topology: { shape: "tree-view" }, table: { shape: "table" },
  gauge: { shape: "bar-chart" }, chip: { shape: "cpu" }, shield: { shape: "shield-check" }, alert: { shape: "exclamation-triangle" },
  calc: { shape: "calculator" }, file: { shape: "file" }, library: { shape: "library" }, gear: { shape: "cog" }, server: { shape: "host" }, folder: { shape: "folder" },
  logout: { shape: "logout" }, sun: { shape: "sun" }, moon: { shape: "moon" }, chevron: { shape: "angle", rotate: 90 },
  down: { shape: "angle", rotate: 180 }, up: { shape: "angle" }, right: { shape: "angle", rotate: 90 }, x: { shape: "times" }, search: { shape: "search" },
  columns: { shape: "view-columns" }, download: { shape: "download" }, plus: { shape: "plus" }, trash: { shape: "trash" },
  external: { shape: "pop-out" }, refresh: { shape: "refresh" }, filter: { shape: "filter" }, database: { shape: "storage" },
  network: { shape: "network-switch" }, print: { shape: "printer" }, cloud: { shape: "cloud" }, tag: { shape: "tag" }, key: { shape: "key" },
  merge: { shape: "forking", rotate: 90 }, user: { shape: "user" }, help: { shape: "help-info" }, home: { shape: "home" }, monitor: { shape: "display" },
  gpu: { shape: "veat-gpu" }, memory: { shape: "veat-memory" }, about: { shape: "info-circle" },
};

// Shapes Clarity does not have, drawn on the same 36 x 36 grid with its 2-unit outline weight.
const DIMM_PINS = [5, 9, 13, 21, 25, 29].map((x) => `M${x} 25h2v4h-2z`).join("");
const LOCAL: Record<string, { o: string; s: string }> = {
  // a memory module: board with four chips and its contacts (the gap is the key notch)
  "veat-memory": {
    o: '<path fill-rule="evenodd" d="M3 9h30a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V10a1 1 0 0 1 1-1Zm1 2v12h28V11Z"/>'
      + '<path d="M7 14h4v6H7zM13 14h4v6h-4zM19 14h4v6h-4zM25 14h4v6h-4z"/>' + `<path d="${DIMM_PINS}"/>`,
    s: '<path fill-rule="evenodd" d="M3 9h30a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V10a1 1 0 0 1 1-1Zm4 5v6h4v-6Zm6 0v6h4v-6Zm6 0v6h4v-6Zm6 0v6h4v-6Z"/>'
      + `<path d="${DIMM_PINS}"/>`,
  },
  // a graphics card: bracket, board with a fan and fins, edge connector
  "veat-gpu": {
    o: '<path d="M2 7h4v2H4v21H2z"/><path fill-rule="evenodd" d="M7 10h26a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V11a1 1 0 0 1 1-1Zm1 2v13h24V12Z"/>'
      + '<path fill-rule="evenodd" d="M16 12.5a6 6 0 1 1 0 12a6 6 0 1 1 0-12Zm0 2a4 4 0 1 0 0 8a4 4 0 1 0 0-8Z"/><circle cx="16" cy="18.5" r="1.4"/>'
      + '<path d="M24 14h6v1.8h-6zM24 17.6h6v1.8h-6zM24 21.2h6v1.8h-6zM11 28h16v3H11z"/>',
    s: '<path d="M2 7h4v2H4v21H2z"/><path fill-rule="evenodd" d="M7 10h26a1 1 0 0 1 1 1v15a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V11a1 1 0 0 1 1-1Zm9 3a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11Zm0 3.8a1.7 1.7 0 1 1 0 3.4a1.7 1.7 0 1 1 0-3.4ZM24 14v1.8h6V14Zm0 3.6v1.8h6v-1.8Zm0 3.6V23h6v-1.8Z"/>'
      + '<path d="M11 28h16v3H11z"/>',
  },
};

export function Icon({ name, size = 16, solid = false, className }: { name: string; size?: number; solid?: boolean; className?: string }) {
  const a = ALIAS[name] ?? { shape: name };
  const shape = SHAPES[a.shape] ?? LOCAL[a.shape];
  if (!shape) return null;
  return (
    <svg className={className ? `ic ${className}` : "ic"} width={size} height={size} viewBox="0 0 36 36" fill="currentColor" aria-hidden="true"
      style={a.rotate ? { transform: `rotate(${a.rotate}deg)` } : undefined}
      dangerouslySetInnerHTML={{ __html: solid ? shape.s : shape.o }} />
  );
}

// Clarity status shapes, filled and coloured by tone; each tone has its own shape so state never relies on colour alone.
const STATUS: Record<string, { shape: string; color: string; solid: boolean }> = {
  crit: { shape: "error-standard", color: "var(--crit)", solid: true },
  serious: { shape: "exclamation-circle", color: "var(--serious)", solid: true },
  warn: { shape: "warning-standard", color: "var(--warn)", solid: true },
  good: { shape: "success-standard", color: "var(--good)", solid: true },
  low: { shape: "info-standard", color: "var(--low)", solid: true },
  neutral: { shape: "minus-circle", color: "var(--muted)", solid: false },
};

export function StatusGlyph({ tone, size = 14 }: { tone: string; size?: number }) {
  const s = STATUS[tone] ?? STATUS.neutral;
  const shape = SHAPES[s.shape];
  return (
    <svg className="ic status" width={size} height={size} viewBox="0 0 36 36" fill={s.color} aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: s.solid ? shape.s : shape.o }} />
  );
}
