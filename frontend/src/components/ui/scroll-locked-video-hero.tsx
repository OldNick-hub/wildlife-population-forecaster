import { useEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";

export interface ScrollLockedVideoHeroProps {
  targetId?: string;
}

const TOTAL_FRAMES = 30;
const FRAME_URLS = Array.from(
  { length: TOTAL_FRAMES },
  (_, i) => `/jungle-frames/frame_${String(i).padStart(2, "0")}.jpg`
);

function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

function drawImageCover(
  ctx: CanvasRenderingContext2D,
  img: HTMLImageElement,
  cw: number,
  ch: number,
  alpha: number
) {
  if (!img.complete || img.naturalWidth === 0) return;
  const sx = img.naturalWidth * 0.04;
  const sy = img.naturalHeight * 0.04;
  const sw = img.naturalWidth * 0.83;
  const sh = img.naturalHeight * 0.76;

  const imgRatio = sw / sh;
  const canvasRatio = cw / Math.max(1, ch);
  let dw = cw;
  let dh = ch;
  if (canvasRatio > imgRatio) {
    dh = dw / imgRatio;
  } else {
    dw = dh * imgRatio;
  }
  const dx = (cw - dw) / 2;
  const dy = (ch - dh) / 2;
  ctx.globalAlpha = alpha;
  ctx.drawImage(img, sx, sy, sw, sh, dx, dy, dw, dh);
}

export function ScrollLockedVideoHero({ targetId = "simulator" }: ScrollLockedVideoHeroProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const framesRef = useRef<HTMLImageElement[]>([]);
  const targetProgressRef = useRef(0);
  const smoothProgressRef = useRef(0);
  const drawFrameRef = useRef<(p: number) => void>(() => {});
  const reducedMotionRef = useRef(false);

  const [progress, setProgress] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => {
      setReducedMotion(mq.matches);
      reducedMotionRef.current = mq.matches;
    };
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    const imgs: HTMLImageElement[] = FRAME_URLS.map((src, idx) => {
      const img = new Image();
      img.decoding = "async";
      if (idx === 0) {
        img.onload = () => drawFrameRef.current(smoothProgressRef.current);
      }
      img.src = src;
      return img;
    });
    framesRef.current = imgs;
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = canvas.clientWidth || window.innerWidth;
      const h = Math.max(1, canvas.clientHeight || window.innerHeight);
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      drawFrameRef.current(smoothProgressRef.current);
    };

    const drawFrame = (p: number) => {
      const cw = canvas.width;
      const ch = canvas.height;
      if (cw === 0 || ch === 0) return;

      const imgs = framesRef.current;
      if (!imgs.length) return;

      const scrubT = smoothstep(0, 0.78, p);
      const exact = scrubT * (TOTAL_FRAMES - 1);
      const i0 = Math.floor(exact);
      const i1 = Math.min(TOTAL_FRAMES - 1, i0 + 1);
      const frac = exact - i0;

      ctx.clearRect(0, 0, cw, ch);
      ctx.fillStyle = "#0b160f";
      ctx.fillRect(0, 0, cw, ch);

      const baseImg = imgs[i0]?.complete && imgs[i0].naturalWidth > 0 ? imgs[i0] : imgs[0];
      if (baseImg) drawImageCover(ctx, baseImg, cw, ch, 1);

      if (i1 !== i0 && frac > 0.005 && imgs[i1]?.complete && imgs[i1].naturalWidth > 0) {
        drawImageCover(ctx, imgs[i1], cw, ch, frac);
      }
      ctx.globalAlpha = 1;
    };

    drawFrameRef.current = drawFrame;
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);

  // Frame-rate-independent dt damping keeps forward and reverse scrolling smooth.
  useEffect(() => {
    let dampRaf = 0;
    let lastReported = -1;
    let lastTime = performance.now();

    const tickDamp = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.004, (now - lastTime) / 1000));
      lastTime = now;

      const target = targetProgressRef.current;
      const cur = smoothProgressRef.current;
      const next = reducedMotionRef.current
        ? target
        : cur + (target - cur) * (1 - Math.exp(-4.8 * dt));
      const settled = Math.abs(target - next) < 0.0004;
      smoothProgressRef.current = settled ? target : next;

      drawFrameRef.current(smoothProgressRef.current);

      if (Math.abs(smoothProgressRef.current - lastReported) > 0.002 || settled) {
        lastReported = smoothProgressRef.current;
        setProgress(smoothProgressRef.current);
      }

      if (!settled) {
        dampRaf = window.requestAnimationFrame(tickDamp);
      } else {
        dampRaf = 0;
      }
    };

    const updateScroll = () => {
      const el = containerRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const scrollable = Math.max(1, el.offsetHeight - window.innerHeight);
      targetProgressRef.current = Math.min(1, Math.max(0, -rect.top / scrollable));
      if (!dampRaf) {
        lastTime = performance.now();
        dampRaf = window.requestAnimationFrame(tickDamp);
      }
    };

    updateScroll();
    window.addEventListener("scroll", updateScroll, { passive: true });
    window.addEventListener("resize", updateScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", updateScroll);
      window.removeEventListener("resize", updateScroll);
      if (dampRaf) window.cancelAnimationFrame(dampRaf);
    };
  }, []);

  const jumpToSimulator = () => {
    document.getElementById(targetId)?.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth" });
  };

  const titleOpacity = 1 - smoothstep(0.08, 0.44, progress);
  const titleShift = smoothstep(0, 0.45, progress) * 26;
  const sheetReveal = smoothstep(0.64, 0.88, progress);
  const revealPercent = Math.round(progress * 100);

  return (
    <section
      ref={containerRef}
      aria-label="Wildlife forecaster introduction"
      className="relative h-[300vh]"
    >
      <div className="sticky top-0 h-screen w-full overflow-hidden bg-[#0b160f]">
        <canvas
          ref={canvasRef}
          aria-hidden="true"
          className="absolute inset-0 block h-full w-full"
        />

        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(circle at 50% 48%, rgba(8, 18, 12, 0.24) 0%, rgba(6, 15, 10, 0.52) 100%)",
          }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 bottom-0 h-32"
          style={{
            background:
              "linear-gradient(to top, rgba(238, 241, 235, 0.82) 0%, rgba(238, 241, 235, 0.16) 55%, transparent 100%)",
            opacity: smoothstep(0.7, 0.98, progress),
          }}
        />

        <header className="relative z-20 mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <span className="font-editorial rounded-full border border-white/15 bg-[#0c1a11]/55 px-3.5 py-1 text-base font-medium tracking-tight text-[#f4f7f2] backdrop-blur-md">
            Wildlife Forecaster
          </span>
          <button
            type="button"
            onClick={jumpToSimulator}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-white/20 bg-[#0c1a11]/60 px-3.5 py-1.5 text-xs font-medium text-[#f4f7f2] backdrop-blur-md transition hover:bg-[#0c1a11]/85 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
          >
            Skip to Forecaster
            <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </header>

        <div className="relative z-10 mx-auto flex h-[calc(100vh-5rem)] max-w-4xl items-center justify-center px-6">
          <div
            style={{
              opacity: titleOpacity,
              transform: reducedMotion ? "none" : `translate3d(0, ${-titleShift}px, 0)`,
              pointerEvents: titleOpacity < 0.15 ? "none" : "auto",
            }}
            className="absolute inset-x-6 mx-auto max-w-3xl text-center"
          >
            <h1 className="font-editorial text-4xl font-medium tracking-tight text-[#f7faf5] drop-shadow-[0_4px_24px_rgba(0,0,0,0.85)] sm:text-6xl">
              Wildlife Population Forecaster
            </h1>
          </div>

          <div
            aria-hidden={sheetReveal < 0.05}
            style={{
              opacity: sheetReveal,
              transform: reducedMotion
                ? "none"
                : `translate3d(0, ${(1 - sheetReveal) * 64}px, 0)`,
              pointerEvents: sheetReveal < 0.25 ? "none" : "auto",
            }}
            className="vellum-panel relative w-full max-w-2xl rounded-2xl p-7 text-left sm:p-8"
          >
            <div className="border-b border-[#142018]/10 pb-4">
              <p className="text-xs font-medium uppercase tracking-[0.14em] text-[#516256]">
                50-Year Animal Forecast
              </p>
              <h2 className="font-editorial mt-1 text-2xl font-medium text-[#142018] sm:text-3xl">
                Will wild animals grow or shrink over the next 50 years?
              </h2>
            </div>

            <div className="mt-5 grid grid-cols-3 gap-4 border-b border-[#142018]/10 pb-5">
              <div>
                <p className="text-xs text-[#516256]">Time Span</p>
                <p className="mt-0.5 text-base font-medium text-[#142018]">50 Years</p>
              </div>
              <div>
                <p className="text-xs text-[#516256]">Compare</p>
                <p className="mt-0.5 text-base font-medium text-[#1e5637]">No Hunting vs. Hunting</p>
              </div>
              <div>
                <p className="text-xs text-[#516256]">History</p>
                <p className="mt-0.5 text-base font-medium text-[#142018]">Saved Locally</p>
              </div>
            </div>

            <div className="mt-5 flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
              <p className="text-sm text-[#516256]">
                Pick an animal below, set its counts and hunting rate, and see what happens.
              </p>
              <button
                type="button"
                onClick={jumpToSimulator}
                className="inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-xl bg-[#142018] px-4 py-2.5 text-sm font-medium text-[#f7f8f4] transition hover:bg-[#1e3124] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#142018]"
              >
                Open Forecaster
                <ArrowDown className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>

        <div className="pointer-events-none absolute inset-x-0 bottom-5 z-20 flex flex-col items-center gap-2">
          <span className="rounded-full border border-white/15 bg-[#0c1a11]/65 px-3.5 py-1 text-xs text-[#f4f7f2] backdrop-blur-md">
            {revealPercent < 78 ? `Scroll to clear bushes · ${revealPercent}%` : `Continue scrolling · ${revealPercent}%`}
          </span>
          <div className="h-1 w-36 overflow-hidden rounded-full bg-white/20">
            <div
              className="h-full rounded-full bg-[#e6efe2]"
              style={{ width: `${revealPercent}%` }}
            />
          </div>
        </div>
      </div>
    </section>
  );
}
