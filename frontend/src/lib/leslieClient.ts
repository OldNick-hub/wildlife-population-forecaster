export interface SpeciesCatalogItem {
  id: number;
  name: string;
  description: string;
  labels: string[];
  pop: number[];
  fert: number[];
  surv: number[];
  runs: SavedRunSummary[];
}

export interface SavedRunSummary {
  run_id: string;
  max_year: number;
  harv_age: number;
  harv_rate: number;
  lam: number;
  survives: number;
  final_pop: number;
}

export interface SimHistoryPoint {
  year: number;
  total_pop: number;
  shares: number[];
  harv_rate?: number;
  harv_age?: number;
  harv_taken?: number;
  lam?: number;
  survives?: boolean;
}

export interface ScenarioResult {
  run_id: string;
  lam: number;
  vec: number[];
  survives: boolean;
  final_pop: number;
  history: SimHistoryPoint[];
}

export interface SimulationComparison {
  species_id: number;
  mat: number[][];
  unharvested: ScenarioResult;
  harvested: ScenarioResult;
  lam_diff: number;
  survival_changed: boolean;
  source: "sqlite-api" | "local-fallback";
}

export interface SimulationInput {
  name: string;
  description: string;
  labels: string[];
  pop: number[]; // pop: starting animals in each age group
  fert: number[]; // fert: babies added per animal each year
  surv: number[]; // surv: chance of moving to next age
  harv: number; // harv: fraction hunted each year
  harv_age: number; // harv_age: which age group is hunted
  years: number;
}

export const DEFAULT_PRESETS: SpeciesCatalogItem[] = [
  {
    id: 1,
    name: "Spotted Deer",
    description: "Fast-growing forest deer herd",
    labels: ["Fawn", "Subadult", "Adult"],
    pop: [120, 80, 40],
    fert: [0.0, 1.4, 0.9],
    surv: [0.65, 0.55],
    runs: [],
  },
  {
    id: 2,
    name: "Bengal Tiger",
    description: "Territorial big cat sensitive to adult hunting",
    labels: ["Cub", "Juvenile", "Subadult", "Adult"],
    pop: [18, 14, 12, 22],
    fert: [0.0, 0.0, 1.1, 2.1],
    surv: [0.65, 0.75, 0.85],
    runs: [],
  },
  {
    id: 3,
    name: "Asian Elephant",
    description: "Slow-growing herd with long adult lives",
    labels: ["Calf", "Juvenile", "Prime Adult"],
    pop: [24, 32, 56],
    fert: [0.0, 0.35, 1.25],
    surv: [0.82, 0.88],
    runs: [],
  },
];

// Local browser calculation when api.py is not running.
function buildLeslieLocal(fert: number[], surv: number[]): number[][] {
  const n = fert.length;
  const mat = Array.from({ length: n }, () => Array<number>(n).fill(0));
  mat[0] = [...fert];
  for (let i = 0; i < surv.length; i++) mat[i + 1][i] = surv[i];
  return mat;
}

function matVecMulLocal(mat: number[][], vec: number[]): number[] {
  return mat.map((row) => row.reduce((acc, val, j) => acc + val * vec[j], 0));
}

function powerIterLocal(mat: number[][]): { lam: number; vec: number[] } {
  const n = mat.length;
  const shifted = mat.map((row, i) => row.map((v, j) => (i === j ? v + 1 : v)));
  let vec = Array<number>(n).fill(1 / n);
  let lam = 0;
  for (let iter = 0; iter < 1500; iter++) {
    const raw = matVecMulLocal(shifted, vec);
    const norm = raw.reduce((a, b) => a + Math.abs(b), 0);
    if (norm === 0) return { lam: 0, vec: Array<number>(n).fill(0) };
    const nxt = raw.map((x) => x / norm);
    const origRaw = matVecMulLocal(mat, nxt);
    const denom = nxt.reduce((a, b) => a + b * b, 0);
    const newLam = denom === 0 ? 0 : nxt.reduce((a, b, i) => a + b * origRaw[i], 0) / denom;
    const diff = Math.max(...nxt.map((v, i) => Math.abs(v - vec[i])));
    vec = nxt;
    if (diff < 1e-9 && Math.abs(newLam - lam) < 1e-9) return { lam: newLam, vec };
    lam = newLam;
  }
  return { lam, vec };
}

function runLocalScenario(input: SimulationInput, harvRate: number): ScenarioResult {
  const mat = buildLeslieLocal(input.fert, input.surv);
  const eff = mat.map((row, i) =>
    i === input.harv_age ? row.map((v) => v * (1 - harvRate)) : [...row]
  );
  const { lam, vec } = powerIterLocal(eff);
  let curr = [...input.pop];
  const calc = (arr: number[]) => {
    const total = arr.reduce((a, b) => a + b, 0);
    return {
      total,
      shares: total > 0 ? arr.map((x) => x / total) : arr.map(() => 0),
    };
  };
  const y0 = calc(curr);
  const history: SimHistoryPoint[] = [{ year: 0, total_pop: y0.total, shares: y0.shares, harv_taken: 0 }];
  for (let yr = 1; yr <= input.years; yr++) {
    curr = matVecMulLocal(mat, curr);
    const taken = curr[input.harv_age] * harvRate;
    curr[input.harv_age] = Math.max(0, curr[input.harv_age] - taken);
    const step = calc(curr);
    history.push({ year: yr, total_pop: step.total, shares: step.shares, harv_taken: taken });
  }
  const finalPop = history[history.length - 1].total_pop;
  return {
    run_id: `local-${harvRate === 0 ? "base" : "harv"}`,
    lam,
    vec,
    survives: lam >= 1.0 && finalPop > 0,
    final_pop: finalPop,
    history,
  };
}

export function computeLocalComparison(input: SimulationInput): SimulationComparison {
  const unharvested = runLocalScenario(input, 0);
  const harvested = runLocalScenario(input, input.harv);
  return {
    species_id: 0,
    mat: buildLeslieLocal(input.fert, input.surv),
    unharvested,
    harvested,
    lam_diff: harvested.lam - unharvested.lam,
    survival_changed: harvested.survives !== unharvested.survives,
    source: "local-fallback",
  };
}

export async function fetchSpeciesCatalog(): Promise<{ species: SpeciesCatalogItem[]; online: boolean }> {
  try {
    const res = await fetch("/api/species");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = (await res.json()) as { species: SpeciesCatalogItem[] };
    return { species: data.species.length ? data.species : DEFAULT_PRESETS, online: true };
  } catch {
    return { species: DEFAULT_PRESETS, online: false };
  }
}

export async function runComparison(input: SimulationInput): Promise<SimulationComparison> {
  try {
    const res = await fetch("/api/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    });
    if (!res.ok) {
      if (res.status >= 500) {
        return computeLocalComparison(input);
      }
      const err = (await res.json().catch(() => ({}))) as { error?: string };
      throw new Error(err.error || `HTTP ${res.status}`);
    }
    const data = (await res.json()) as Omit<SimulationComparison, "source">;
    return { ...data, source: "sqlite-api" };
  } catch (err) {
    if (err instanceof TypeError || (err instanceof Error && err.message.includes("Failed to fetch"))) {
      return computeLocalComparison(input);
    }
    throw err;
  }
}
