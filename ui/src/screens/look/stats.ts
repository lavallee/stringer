// The statistics behind "This figure": rank correlation, partial rank correlation accounting
// for a third measure, the joint fit of two predictors, quantiles and bins. The
// tests pin the numbers.

export type Rowish = { values: Record<string, number | null | undefined> };
export type Association = { n: number; raw: number | null; adjusted: number | null; xControl: number | null; yControl: number | null };

/** Average ranks for ties. Inputs are finite, paired observations. */
export function ranks(values: number[]): number[] {
  const ordered = values.map((value, index) => ({ value, index })).sort((a, b) => a.value - b.value);
  const result = Array<number>(values.length);
  for (let start = 0; start < ordered.length; ) {
    let end = start + 1;
    while (end < ordered.length && ordered[end].value === ordered[start].value) end++;
    for (let i = start; i < end; i++) result[ordered[i].index] = (start + end + 1) / 2;
    start = end;
  }
  return result;
}

function correlation(a: number[], b: number[]): number | null {
  const mean = (values: number[]) => values.reduce((sum, v) => sum + v, 0) / values.length;
  const ma = mean(a);
  const mb = mean(b);
  let aa = 0;
  let bb = 0;
  let ab = 0;
  for (let i = 0; i < a.length; i++) {
    const x = a[i] - ma;
    const y = b[i] - mb;
    aa += x * x;
    bb += y * y;
    ab += x * y;
  }
  return aa && bb ? ab / Math.sqrt(aa * bb) : null;
}

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** Spearman's rho between x and y, and (with a control) the partial rho; needs 10 complete rows. */
export function association(rows: Rowish[], x: string, y: string, control = ""): Association {
  const pairs = rows.filter((r) => [x, y, ...(control ? [control] : [])].every((k) => finite(r.values[k])));
  const n = pairs.length;
  const result: Association = { n, raw: null, adjusted: null, xControl: null, yControl: null };
  if (n < 10) return result;
  const ranked = (k: string) => ranks(pairs.map((r) => r.values[k] as number));
  const a = ranked(x);
  const b = ranked(y);
  result.raw = correlation(a, b);
  if (!control || result.raw === null) return result;
  const c = ranked(control);
  const ac = correlation(a, c);
  const bc = correlation(b, c);
  result.xControl = ac;
  result.yControl = bc;
  if (ac === null || bc === null) return result;
  const denominator = Math.sqrt((1 - ac * ac) * (1 - bc * bc));
  if (denominator > 1e-10) result.adjusted = Math.max(-1, Math.min(1, (result.raw - ac * bc) / denominator));
  return result;
}

/** Multiple R-squared from the three complete-case rank correlations. */
export function jointRankFit(score: Pick<Association, "raw" | "xControl" | "yControl">): number | null {
  const { raw: xy, xControl: xz, yControl: yz } = score;
  if (!finite(xy) || !finite(xz) || !finite(yz)) return null;
  const independent = 1 - xz * xz;
  if (independent < 1e-10) return null;
  return Math.max(0, Math.min(1, xy * xy + (yz - xy * xz) ** 2 / independent));
}

export function quantiles(values: (number | null | undefined)[], fractions: number[]): number[] {
  const sorted = values.filter(finite).sort((a, b) => a - b);
  if (!sorted.length) return [];
  return fractions.map((f) => {
    const i = (sorted.length - 1) * f;
    const base = Math.floor(i);
    return sorted[base] + (sorted[Math.ceil(i)] - sorted[base]) * (i - base);
  });
}

/** Which bin a value falls in, given ascending breaks; -1 for no value. */
export function bin(value: number | null | undefined, breaks: number[]): number {
  if (!finite(value)) return -1;
  return breaks.reduce((i, cut) => i + Number(value > cut), 0);
}

/**
 * The centre of an area's boundary box, from an absolute polygon path (M, L and Z only); null
 * for anything else, which needs a real geometry reader.
 */
export function boundaryCenter(path: string): [number, number] | null {
  if (!path || /[a-zA-Z]/.test(path.replace(/[MLZ]/g, ""))) return null;
  const coords = path.match(/-?(?:\d*\.)?\d+/g)?.map(Number);
  if (!coords || coords.length < 6 || coords.length % 2) return null;
  const xs = coords.filter((_, i) => i % 2 === 0);
  const ys = coords.filter((_, i) => i % 2 === 1);
  return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
}
