// Number, size and date formatting shared by every view.

const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

export const DASH = "–";
const none = (v: unknown): v is null | undefined => v === null || v === undefined || v === "";

export const int = (v: unknown) => (none(v) ? DASH : nf0.format(Number(v)));
export const num = (v: unknown, digits: 1 | 2 = 1) => (none(v) ? DASH : (digits === 2 ? nf2 : nf1).format(Number(v)));
export const pct = (v: unknown) => (none(v) ? DASH : `${nf1.format(Number(v))}%`);
export const ratio = (v: unknown) => (none(v) ? DASH : `${nf2.format(Number(v))} : 1`);

/** Compact count: 1,284 / 12.9K / 4.2M */
export const compact = (v: unknown) => {
  if (none(v)) return DASH;
  const n = Number(v);
  if (Math.abs(n) < 10_000) return nf0.format(n);
  if (Math.abs(n) < 1_000_000) return `${nf1.format(n / 1_000)}K`;
  return `${nf1.format(n / 1_000_000)}M`;
};

/** MiB -> MiB / GiB / TiB (sign preserved) */
export const mib = (v: unknown): string => {
  if (none(v)) return DASH;
  const n = Number(v);
  if (n < 0) return `-${mib(-n)}`;
  if (n < 1024) return `${nf0.format(n)} MiB`;
  if (n < 1024 * 1024) return `${nf1.format(n / 1024)} GiB`;
  return `${nf2.format(n / 1024 / 1024)} TiB`;
};

export const gib = (v: unknown) => (none(v) ? DASH : mib(Number(v) * 1024));
export const tib = (v: unknown) => (none(v) ? DASH : `${nf1.format(Number(v))} TiB`);
export const mhz = (v: unknown) => {
  if (none(v)) return DASH;
  const n = Number(v);
  if (n < 0) return "Unlimited";
  return n >= 1000 ? `${nf1.format(n / 1000)} GHz` : `${nf0.format(n)} MHz`;
};

export const date = (v: unknown) => {
  if (none(v)) return DASH;
  const d = typeof v === "number" ? new Date(v * 1000) : new Date(String(v));
  return isNaN(d.getTime()) ? String(v) : d.toISOString().slice(0, 10);
};

export const dateTime = (v: unknown) => {
  if (none(v)) return DASH;
  const d = typeof v === "number" ? new Date(v * 1000) : new Date(String(v));
  return isNaN(d.getTime()) ? String(v) : `${d.toISOString().slice(0, 10)} ${d.toISOString().slice(11, 16)}`;
};

export const bytes = (v: unknown) => {
  if (none(v)) return DASH;
  const n = Number(v);
  return n < 1e6 ? `${nf0.format(n / 1e3)} KB` : `${nf1.format(n / 1e6)} MB`;
};

export const speed = (mbps: unknown) => (none(mbps) ? DASH : Number(mbps) >= 1000 ? `${nf0.format(Number(mbps) / 1000)} GbE` : `${mbps} Mb/s`);

export const plural = (n: number, one: string, many = `${one}s`) => `${int(n)} ${n === 1 ? one : many}`;

/** Format a grid cell by its column format. */
export function cell(v: unknown, fmt: string): string {
  switch (fmt) {
    case "int":
      return int(v);
    case "num":
      return num(v, 2);
    case "pct":
      return pct(v);
    case "mib":
      return mib(v);
    case "mhz":
      return mhz(v);
    case "date":
      return typeof v === "string" && v.length > 10 && !v.endsWith("00:00:00") ? dateTime(v) : date(v);
    case "bool":
      return none(v) ? DASH : v ? "Yes" : "No";
    default:
      return none(v) ? DASH : Array.isArray(v) ? v.join(", ") : String(v);
  }
}
