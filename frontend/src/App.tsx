import { useEffect, useId, useState } from "react";
import { Plus, RefreshCw, Trash2 } from "lucide-react";

import { AgeSharesComparison, PopulationTrajectoryChart } from "@/components/JungleCharts";
import { ScrollLockedVideoHero } from "@/components/ui/scroll-locked-video-hero";
import {
  computeLocalComparison,
  DEFAULT_PRESETS,
  fetchSpeciesCatalog,
  runComparison,
  type SimulationComparison,
  type SimulationInput,
  type SpeciesCatalogItem,
} from "@/lib/leslieClient";

function toSimInput(sp: SpeciesCatalogItem): SimulationInput {
  return {
    name: sp.name,
    description: sp.description,
    labels: [...sp.labels],
    pop: [...sp.pop],
    fert: [...sp.fert],
    surv: [...sp.surv],
    harv: 0.15,
    harv_age: Math.max(0, sp.labels.length - 1),
    years: 50,
  };
}

function formatCount(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 10_000) return `${(n / 1_000).toFixed(1)}k`;
  return n.toFixed(0);
}

function trendWord(lam: number, finalPop: number): "Grows" | "Stays steady" | "Drops" {
  if (finalPop <= 0) return "Drops";
  if (Math.abs(lam - 1.0) < 0.005) return "Stays steady";
  return lam >= 1.0 ? "Grows" : "Drops";
}

export function App() {
  const harvSliderId = useId();
  const yearsSliderId = useId();

  const [catalog, setCatalog] = useState<SpeciesCatalogItem[]>(DEFAULT_PRESETS);
  const [apiOnline, setApiOnline] = useState<boolean>(false);
  const [form, setForm] = useState<SimulationInput>(() => toSimInput(DEFAULT_PRESETS[0]));
  const [result, setResult] = useState<SimulationComparison>(() =>
    computeLocalComparison(toSimInput(DEFAULT_PRESETS[0]))
  );
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchSpeciesCatalog().then(({ species, online }) => {
      if (!active) return;
      setCatalog(species);
      setApiOnline(online);
      const initial = toSimInput(species[0]);
      setForm(initial);
      runComparison(initial).then((res) => {
        if (!active) return;
        setResult(res);
        if (res.source === "sqlite-api") {
          fetchSpeciesCatalog().then((refreshed) => {
            if (active) setCatalog(refreshed.species);
          });
        }
      });
    });
    return () => {
      active = false;
    };
  }, []);

  const selectedSpecies = catalog.find((s) => s.name === form.name);

  const handleSelectPreset = (sp: SpeciesCatalogItem) => {
    const next = toSimInput(sp);
    setForm(next);
    setErrorMsg(null);
    setResult(computeLocalComparison(next));
  };

  const handleRunAndSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    try {
      const nextRes = await runComparison(form);
      setResult(nextRes);
      if (nextRes.source === "sqlite-api") {
        setApiOnline(true);
        const refreshed = await fetchSpeciesCatalog();
        setCatalog(refreshed.species);
      } else {
        setApiOnline(false);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not run forecast");
    } finally {
      setSaving(false);
    }
  };

  const updateAgeCount = (delta: 1 | -1) => {
    const n = form.labels.length;
    if (delta === -1 && n <= 2) return;
    if (delta === 1 && n >= 5) return;

    if (delta === 1) {
      const next: SimulationInput = {
        ...form,
        labels: [...form.labels, `Age ${n}`],
        pop: [...form.pop, 20],
        fert: [...form.fert, 0.5],
        surv: [...form.surv, 0.5],
      };
      setForm(next);
      setResult(computeLocalComparison(next));
    } else {
      const next: SimulationInput = {
        ...form,
        labels: form.labels.slice(0, -1),
        pop: form.pop.slice(0, -1),
        fert: form.fert.slice(0, -1),
        surv: form.surv.slice(0, -2),
        harv_age: Math.min(form.harv_age, n - 2),
      };
      setForm(next);
      setResult(computeLocalComparison(next));
    }
  };

  const updateField = (nextForm: SimulationInput) => {
    setForm(nextForm);
    setErrorMsg(null);
    setResult(computeLocalComparison(nextForm));
  };

  const harv = result.harvested;
  const unharv = result.unharvested;
  const year0Shares = harv.history[0]?.shares ?? [];
  const finalShares = harv.history[harv.history.length - 1]?.shares ?? [];
  const startTotal = form.pop.reduce((a, b) => a + b, 0);
  const harvPct = Math.round(form.harv * 100);
  const huntedLabel = form.labels[form.harv_age] ?? "chosen group";
  const harvTrend = trendWord(harv.lam, harv.final_pop);
  const baseTrend = trendWord(unharv.lam, unharv.final_pop);

  let summaryLine = "";
  if (harv.final_pop <= 0) {
    summaryLine = `With ${harvPct}% hunting on ${huntedLabel}, ${form.name} runs out of animals within ${form.years} years.`;
  } else if (harvTrend === "Stays steady") {
    summaryLine = `With ${harvPct}% hunting on ${huntedLabel}, ${form.name} stays steady near ${formatCount(harv.final_pop)} animals over ${form.years} years.`;
  } else if (harvTrend === "Grows") {
    summaryLine = `With ${harvPct}% hunting on ${huntedLabel}, ${form.name} grows from ${formatCount(startTotal)} to ${formatCount(harv.final_pop)} animals over ${form.years} years.`;
  } else {
    summaryLine = `With ${harvPct}% hunting on ${huntedLabel}, ${form.name} drops from ${formatCount(startTotal)} to ${formatCount(harv.final_pop)} animals over ${form.years} years.`;
  }

  return (
    <div className="relative min-h-screen bg-[#eef1eb] text-[#142018]">
      <ScrollLockedVideoHero targetId="simulator" />

      <div className="relative">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-cover bg-fixed bg-center opacity-[0.14] blur-[2px]"
          style={{ backgroundImage: "url('/jungle-frames/frame_29.jpg')" }}
        />

        <main id="simulator" className="relative z-10 mx-auto max-w-6xl px-6 pb-20 pt-16">
          {/* Plain-English Header */}
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#142018]/12 pb-6">
            <div>
              <p className="text-xs font-medium uppercase tracking-[0.16em] text-[#516256]">
                50-Year Wildlife Check
              </p>
              <h2 className="font-editorial mt-1 text-3xl font-medium tracking-tight text-[#142018] sm:text-4xl">
                Wildlife Population Forecaster
              </h2>
              <p className="mt-1.5 text-sm text-[#516256]">
                We check whether wild animals will grow or shrink over the next 50 years.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <span className="text-xs text-[#516256]">
                {apiOnline ? "Saved to database" : "Browser preview"}
              </span>
              <button
                type="button"
                onClick={handleRunAndSave}
                disabled={saving}
                className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-[#142018] px-4 py-2.5 text-sm font-medium text-[#f7f8f4] transition hover:bg-[#223529] disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#142018]"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${saving ? "animate-spin" : ""}`} aria-hidden="true" />
                {saving ? "Saving..." : apiOnline ? "Run & Save" : "Update Forecast"}
              </button>
            </div>
          </div>

          {/* Pick an animal */}
          <div className="mt-6 flex flex-wrap items-center gap-6 border-b border-[#142018]/10">
            <span className="pb-3 text-xs font-medium uppercase tracking-wider text-[#516256]">
              Pick an animal:
            </span>
            {catalog.map((sp) => {
              const active = sp.name === form.name;
              return (
                <button
                  key={sp.name}
                  type="button"
                  onClick={() => handleSelectPreset(sp)}
                  className={`-mb-px cursor-pointer border-b-2 pb-3 text-sm font-medium transition focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#142018] ${
                    active
                      ? "border-[#142018] text-[#142018]"
                      : "border-transparent text-[#516256] hover:text-[#142018]"
                  }`}
                >
                  {sp.name}
                </button>
              );
            })}
          </div>

          {errorMsg && (
            <div role="alert" className="mt-4 rounded-xl border border-[#a63a3a]/30 bg-[#f9eded] px-4 py-3 text-sm text-[#7f2323]">
              {errorMsg}
            </div>
          )}

          <div className="mt-8 grid gap-6 lg:grid-cols-12">
            {/* Left Controls */}
            <section aria-label="Animal counts and hunting settings" className="vellum-card rounded-2xl p-6 lg:col-span-5">
              <div className="flex items-start justify-between gap-2 border-b border-[#142018]/10 pb-4">
                <div>
                  <h3 className="font-editorial text-2xl font-medium text-[#142018]">{form.name}</h3>
                  <p className="mt-0.5 text-xs text-[#516256]">{form.description}</p>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label="Add age group"
                    onClick={() => updateAgeCount(1)}
                    disabled={form.labels.length >= 5}
                    className="cursor-pointer rounded-lg border border-[#142018]/15 p-1.5 text-[#142018] hover:bg-[#142018]/5 disabled:opacity-35 focus-visible:outline-2 focus-visible:outline-[#142018]"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    aria-label="Remove last age group"
                    onClick={() => updateAgeCount(-1)}
                    disabled={form.labels.length <= 2}
                    className="cursor-pointer rounded-lg border border-[#142018]/15 p-1.5 text-[#142018] hover:bg-[#142018]/5 disabled:opacity-35 focus-visible:outline-2 focus-visible:outline-[#142018]"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>

              <div className="mt-4 space-y-2.5">
                <div className="grid grid-cols-12 gap-2 text-[11px] font-medium text-[#516256]">
                  <span className="col-span-4">Age group</span>
                  <span className="col-span-3">Starting</span>
                  <span className="col-span-2">Babies/yr</span>
                  <span className="col-span-3">Survives</span>
                </div>

                {form.labels.map((label, i) => (
                  <div key={i} className="grid grid-cols-12 items-center gap-2">
                    <input
                      aria-label={`Age group ${i} name`}
                      value={label}
                      onChange={(e) => {
                        const labels = [...form.labels];
                        labels[i] = e.target.value;
                        updateField({ ...form, labels });
                      }}
                      className="col-span-4 rounded-lg border border-[#142018]/15 bg-white/65 px-2.5 py-1.5 text-xs text-[#142018] focus:border-[#142018] focus:outline-none"
                    />
                    <input
                      aria-label={`${label} starting animals`}
                      type="number"
                      min={0}
                      step={1}
                      value={form.pop[i]}
                      onChange={(e) => {
                        const pop = [...form.pop];
                        pop[i] = Math.max(0, Number(e.target.value) || 0);
                        updateField({ ...form, pop });
                      }}
                      className="font-mono-num col-span-3 rounded-lg border border-[#142018]/15 bg-white/65 px-2 py-1.5 text-xs text-[#142018] focus:border-[#142018] focus:outline-none"
                    />
                    <input
                      aria-label={`${label} babies per year`}
                      type="number"
                      min={0}
                      step={0.05}
                      value={form.fert[i]}
                      onChange={(e) => {
                        const fert = [...form.fert];
                        fert[i] = Math.max(0, Number(e.target.value) || 0);
                        updateField({ ...form, fert });
                      }}
                      className="font-mono-num col-span-2 rounded-lg border border-[#142018]/15 bg-white/65 px-2 py-1.5 text-xs text-[#142018] focus:border-[#142018] focus:outline-none"
                    />
                    {i < form.surv.length ? (
                      <input
                        aria-label={`${label} chance to survive to next age`}
                        type="number"
                        min={0}
                        max={1}
                        step={0.05}
                        value={form.surv[i]}
                        onChange={(e) => {
                          const surv = [...form.surv];
                          surv[i] = Math.min(1, Math.max(0, Number(e.target.value) || 0));
                          updateField({ ...form, surv });
                        }}
                        className="font-mono-num col-span-3 rounded-lg border border-[#142018]/15 bg-white/65 px-2 py-1.5 text-xs text-[#142018] focus:border-[#142018] focus:outline-none"
                      />
                    ) : (
                      <span className="col-span-3 text-center text-xs text-[#516256]/60">—</span>
                    )}
                  </div>
                ))}
              </div>

              <div className="mt-6 space-y-5 border-t border-[#142018]/10 pt-5">
                <div>
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor={harvSliderId} className="font-medium text-[#142018]">
                      Hunting / harvesting each year
                    </label>
                    <span className="font-mono-num font-medium text-[#b36b16]">
                      {harvPct}%
                    </span>
                  </div>
                  <input
                    id={harvSliderId}
                    type="range"
                    min={0}
                    max={90}
                    step={1}
                    value={harvPct}
                    aria-valuetext={`${harvPct} percent hunting each year`}
                    style={
                      {
                        "--attr-min": 0,
                        "--attr-max": 90,
                        "--control-value": harvPct,
                        "--slider-fill-color": "#b36b16",
                      } as React.CSSProperties
                    }
                    onChange={(e) => updateField({ ...form, harv: Number(e.target.value) / 100 })}
                    className="vellum-slider mt-1"
                  />
                </div>

                <div>
                  <span className="block text-xs font-medium text-[#142018]">
                    Which age group is hunted
                  </span>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {form.labels.map((label, idx) => (
                      <button
                        key={`${label}-${idx}`}
                        type="button"
                        onClick={() => updateField({ ...form, harv_age: idx })}
                        className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-medium transition focus-visible:outline-2 focus-visible:outline-[#142018] ${
                          form.harv_age === idx
                            ? "border-[#142018] bg-[#142018] text-[#f7f8f4]"
                            : "border-[#142018]/15 bg-white/60 text-[#516256] hover:text-[#142018]"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between text-xs">
                    <label htmlFor={yearsSliderId} className="font-medium text-[#142018]">
                      How many years to check
                    </label>
                    <span className="font-mono-num font-medium text-[#142018]">{form.years} years</span>
                  </div>
                  <input
                    id={yearsSliderId}
                    type="range"
                    min={10}
                    max={100}
                    step={5}
                    value={form.years}
                    aria-valuetext={`${form.years} years`}
                    style={
                      {
                        "--attr-min": 10,
                        "--attr-max": 100,
                        "--control-value": form.years,
                      } as React.CSSProperties
                    }
                    onChange={(e) => updateField({ ...form, years: Number(e.target.value) })}
                    className="vellum-slider mt-1"
                  />
                </div>
              </div>
            </section>

            {/* Right Results */}
            <section aria-label="Forecast results" className="space-y-6 lg:col-span-7">
              {/* Plain-English One-Line Summary */}
              <div className="vellum-card rounded-2xl px-5 py-4">
                <p className="text-sm font-medium text-[#142018]">{summaryLine}</p>
              </div>

              {/* 4 Simple Outcome Cards */}
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <div className="vellum-card rounded-2xl p-4">
                  <p className="text-xs text-[#516256]">No Hunting</p>
                  <p className="font-editorial mt-1 text-2xl font-medium text-[#1e5637]">
                    {baseTrend}
                  </p>
                  <p className="font-mono-num mt-1 text-xs text-[#516256]">
                    {unharv.lam.toFixed(2)}× per year
                  </p>
                </div>

                <div className="vellum-card rounded-2xl p-4">
                  <p className="text-xs text-[#516256]">With Hunting</p>
                  <p
                    className={`font-editorial mt-1 text-2xl font-medium ${
                      harvTrend === "Drops" ? "text-[#a63a3a]" : "text-[#b36b16]"
                    }`}
                  >
                    {harvTrend}
                  </p>
                  <p className="font-mono-num mt-1 text-xs text-[#516256]">
                    {harv.lam.toFixed(2)}× per year
                  </p>
                </div>

                <div className="vellum-card rounded-2xl p-4">
                  <p className="text-xs text-[#516256]">Starting Herd</p>
                  <p className="font-mono-num mt-1 text-2xl font-medium text-[#142018]">
                    {formatCount(startTotal)}
                  </p>
                  <p className="mt-1 text-xs text-[#516256]">Animals at Year 0</p>
                </div>

                <div className="vellum-card rounded-2xl p-4">
                  <p className="text-xs text-[#516256]">Year {form.years} Herd</p>
                  <p className="font-mono-num mt-1 text-2xl font-medium text-[#142018]">
                    {formatCount(harv.final_pop)}
                  </p>
                  <p className="font-mono-num mt-1 text-xs text-[#516256]">
                    {formatCount(unharv.final_pop)} without hunting
                  </p>
                </div>
              </div>

              <PopulationTrajectoryChart
                unharvested={unharv.history}
                harvested={harv.history}
                harvRate={form.harv}
              />

              <AgeSharesComparison
                labels={form.labels}
                year0Shares={year0Shares}
                finalShares={finalShares}
                years={form.years}
              />

              {/* Optional Technical Math & Saved Runs */}
              <details className="vellum-card editorial-details rounded-2xl p-5">
                <summary className="text-sm font-medium text-[#142018]">
                  Math details (optional): Leslie matrix, growth rate &amp; saved runs
                </summary>

                <div className="mt-5 space-y-5 border-t border-[#142018]/10 pt-5">
                  <div className="grid gap-5 md:grid-cols-2">
                    <div>
                      <p className="text-xs font-medium text-[#516256]">Leslie Matrix (L)</p>
                      <div className="mt-2 overflow-x-auto rounded-xl border border-[#142018]/10 bg-white/60 p-3">
                        <table className="w-full text-center font-mono-num text-xs">
                          <tbody>
                            {result.mat.map((row, r) => (
                              <tr key={r}>
                                {row.map((val, c) => (
                                  <td key={c} className="px-2 py-1 text-[#142018]">
                                    {val.toFixed(2)}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>

                    <div>
                      <p className="text-xs font-medium text-[#516256]">
                        Dominant Eigenvalue (λ₁) &amp; Stable Age Vector (vec)
                      </p>
                      <div className="mt-2 space-y-2 rounded-xl border border-[#142018]/10 bg-white/60 p-3 font-mono-num text-xs text-[#142018]">
                        <p>λ₁ (no hunting) = {unharv.lam.toFixed(6)}</p>
                        <p>λ₁ (harvested)  = {harv.lam.toFixed(6)}</p>
                        <p>vec = [{harv.vec.map((x) => x.toFixed(4)).join(", ")}]</p>
                      </div>
                    </div>
                  </div>

                  <div>
                    <p className="text-xs font-medium text-[#516256]">
                      Saved SQLite Runs ({selectedSpecies?.runs.length ?? 0} for {form.name})
                    </p>
                    {selectedSpecies && selectedSpecies.runs.length > 0 ? (
                      <div className="mt-2 overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="border-b border-[#142018]/10 text-[#516256]">
                              <th className="py-2 pr-3 font-medium">Run ID</th>
                              <th className="py-2 pr-3 font-medium">Hunting</th>
                              <th className="py-2 pr-3 font-medium">λ₁</th>
                              <th className="py-2 pr-3 font-medium">Final Total</th>
                              <th className="py-2 font-medium">Result</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-[#142018]/8 font-mono-num">
                            {selectedSpecies.runs.map((r) => (
                              <tr key={r.run_id}>
                                <td className="py-2 pr-3 text-[#142018]">{r.run_id}</td>
                                <td className="py-2 pr-3 text-[#b36b16]">
                                  {(r.harv_rate * 100).toFixed(0)}% (age {r.harv_age})
                                </td>
                                <td className="py-2 pr-3 text-[#1e5637]">{r.lam.toFixed(4)}</td>
                                <td className="py-2 pr-3 text-[#142018]">{r.final_pop.toFixed(1)}</td>
                                <td className="py-2">{r.survives ? "Grows" : "Drops"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="mt-2 text-xs text-[#516256]">
                        Click &ldquo;Run &amp; Save&rdquo; while <code className="font-mono-num">python api.py</code> is running to save runs to SQLite.
                      </p>
                    )}
                  </div>
                </div>
              </details>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}

export default App;
