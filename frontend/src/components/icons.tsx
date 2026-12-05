import { SHAPES } from "./clarityShapes";

// Clarity (VCF Operations) icon shapes, drawn inline so the appliance needs no icon font or CDN.
// VEAT's names map onto Clarity shape names; `rotate` turns the one "angle" shape into chevrons.
const ALIAS: Record<string, { shape: string; rotate?: number }> = {
  dashboard: { shape: "dashboard" }, upload: { shape: "upload" }, topology: { shape: "tree-view" }, table: { shape: "table" },
  gauge: { shape: "bar-chart" }, chip: { shape: "cpu" }, shield: { shape: "shield-check" }, alert: { shape: "exclamation-triangle" },
  calc: { shape: "calculator" }, file: { shape: "file" }, gear: { shape: "cog" }, server: { shape: "host" }, folder: { shape: "folder" },
  logout: { shape: "logout" }, sun: { shape: "sun" }, moon: { shape: "moon" }, chevron: { shape: "angle", rotate: 90 },
  down: { shape: "angle", rotate: 180 }, up: { shape: "angle" }, x: { shape: "times" }, search: { shape: "search" },
  columns: { shape: "view-columns" }, download: { shape: "download" }, plus: { shape: "plus" }, trash: { shape: "trash" },
  external: { shape: "pop-out" }, refresh: { shape: "refresh" }, filter: { shape: "filter" }, database: { shape: "storage" },
  network: { shape: "network-switch" }, print: { shape: "printer" }, cloud: { shape: "cloud" }, tag: { shape: "tag" }, key: { shape: "key" },
  merge: { shape: "forking", rotate: 90 }, user: { shape: "user" }, help: { shape: "help-info" }, home: { shape: "home" }, monitor: { shape: "display" },
};

export function Icon({ name, size = 16, solid = false, className }: { name: string; size?: number; solid?: boolean; className?: string }) {
  const a = ALIAS[name] ?? { shape: name };
  const shape = SHAPES[a.shape];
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
