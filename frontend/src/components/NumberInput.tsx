import { useEffect, useRef, useState } from "react";

/** 4 → "4", 0.05 → "0.05", 1.3333333 → "1.333333" */
const fmt = (v: number) => String(Number(v.toFixed(6)));

type Check = { ok: true; n: number } | { ok: false; why: string };

/**
 * Numeric input that only ever reports values inside [min, max] (whole numbers when `integer`).
 *
 * Typing is free: while the text is empty, not a number or out of range, the field is flagged and nothing is
 * passed on, so the page keeps working with the last valid value. Leaving the field (or Enter) puts the last
 * valid value back and says why; Escape does the same without the message.
 */
export function NumberInput({ value, onChange, min, max, step = 1, integer = false, label, disabled }: {
  value: number; onChange: (v: number) => void; min: number; max: number; step?: number; integer?: boolean;
  label?: string; disabled?: boolean;
}) {
  const [draft, setDraft] = useState(() => fmt(value));
  const [note, setNote] = useState<string | null>(null);
  const editing = useRef(false);
  useEffect(() => {
    if (!editing.current) setDraft(fmt(value));
  }, [value]);

  const check = (text: string): Check => {
    const t = text.trim();
    if (t === "") return { ok: false, why: "Enter a number" };
    const n = Number(t);
    if (!Number.isFinite(n)) return { ok: false, why: "Not a number" };
    if (integer && !Number.isInteger(n)) return { ok: false, why: "Whole numbers only" };
    if (n < min) return { ok: false, why: `Below the minimum of ${fmt(min)}` };
    if (n > max) return { ok: false, why: `Above the maximum of ${fmt(max)}` };
    return { ok: true, n };
  };
  const state = check(draft);
  const range = `${fmt(min)} to ${fmt(max)}${integer ? ", whole numbers" : ""}`;
  const revert = (explain: boolean) => {
    if (explain) setNote(`${draft.trim() === "" ? "An empty value" : draft.trim()} is not allowed (${range}): kept ${fmt(value)}.`);
    setDraft(fmt(value));
  };

  return (
    <>
      <input className={`input${state.ok ? "" : " invalid"}`} type="number" inputMode="decimal" value={draft} min={min} max={max} step={step}
        aria-label={label} aria-invalid={!state.ok} disabled={disabled} title={`Allowed: ${range}`}
        onFocus={() => { editing.current = true; }}
        onChange={(e) => {
          const text = e.target.value;
          setDraft(text);
          setNote(null);
          const r = check(text);
          if (r.ok && r.n !== value) onChange(r.n);
        }}
        onBlur={() => {
          editing.current = false;
          if (state.ok) setDraft(fmt(state.n));
          else revert(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
          if (e.key === "Escape") {
            revert(false);
            setNote(null);
          }
        }} />
      {!state.ok ? <span className="field-error" role="alert">{state.why}. Allowed: {range}.</span>
        : note && <span className="field-error soft" role="status">{note}</span>}
    </>
  );
}
