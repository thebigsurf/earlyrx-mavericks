import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode, RefObject } from "react";

/** True when the visitor asked for less motion. Call only inside effects: it reads `window`. */
function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function canObserve(): boolean {
  return typeof window !== "undefined" && typeof window.IntersectionObserver === "function";
}

type RevealTag = "div" | "ol" | "ul" | "dl" | "section";

interface RevealProps {
  as?: RevealTag;
  /** Stagger the direct children instead of moving the block as one. */
  stagger?: boolean;
  className?: string;
  style?: CSSProperties;
  children: ReactNode;
  "aria-labelledby"?: string;
}

/**
 * Fades and lifts a block the first time it scrolls into view. The block is rendered visible and is hidden
 * only after the observer reports it is below the fold, so no JS, no IntersectionObserver and reduced motion
 * all show the content as it is.
 */
export function Reveal({ as = "div", stagger = false, className = "", children, ...rest }: RevealProps) {
  const ref = useRef<HTMLElement | null>(null);
  const [state, setState] = useState<"hidden" | "shown" | undefined>(undefined);

  useEffect(() => {
    const el = ref.current;
    if (!el || !canObserve() || prefersReducedMotion()) return;
    const io = new IntersectionObserver(
      (entries) => {
        const entry = entries[entries.length - 1];
        if (!entry) return;
        if (entry.isIntersecting) {
          setState("shown");
          io.disconnect();
        } else {
          setState("hidden");
        }
      },
      { threshold: 0, rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const Tag = as as "div";
  return (
    <Tag
      ref={ref as RefObject<HTMLDivElement>}
      data-reveal={state}
      className={`${stagger ? "lm-stagger" : "lm-reveal"} ${className}`.trim()}
      {...rest}
    >
      {children}
    </Tag>
  );
}

const NUMBER = /\d[\d,]*(?:\.\d+)?/;

/** Rewrites the first number in `value` at `progress` (0 to 1), keeping its decimals and thousands commas. */
function frame(value: string, progress: number): string {
  return value.replace(NUMBER, (token) => {
    const target = Number(token.replace(/,/g, ""));
    const decimals = token.includes(".") ? token.length - token.indexOf(".") - 1 : 0;
    const now = target * progress;
    return token.includes(",")
      ? now.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
      : now.toFixed(decimals);
  });
}

/**
 * Counts the first number in `value` up from 0 when it scrolls into view, then shows `value` exactly.
 * The server-rendered text is always the final value, and the final value keeps holding the space while the
 * count runs, so nothing shifts. A value with no number above zero is shown as is.
 */
export function CountUp({ value, duration = 900 }: { value: string; duration?: number }) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const [live, setLive] = useState<string | null>(null);

  useEffect(() => {
    const el = ref.current;
    const match = NUMBER.exec(value);
    if (!el || !match || !(Number(match[0].replace(/,/g, "")) > 0)) return;
    if (!canObserve() || prefersReducedMotion() || typeof window.requestAnimationFrame !== "function") return;

    let raf = 0;
    const run = (): void => {
      const start = performance.now();
      const tick = (now: number): void => {
        const t = Math.min(1, (now - start) / duration);
        if (t >= 1) {
          setLive(null);
          return;
        }
        setLive(frame(value, 1 - Math.pow(1 - t, 3)));
        raf = window.requestAnimationFrame(tick);
      };
      raf = window.requestAnimationFrame(tick);
    };

    const io = new IntersectionObserver(
      (entries) => {
        const entry = entries[entries.length - 1];
        if (!entry) return;
        // The number is never parked at zero while it waits: a visitor must not catch "0 / 55" on screen.
        if (!entry.isIntersecting) return;
        io.disconnect();
        run();
      },
      { threshold: 0, rootMargin: "0px 0px -12% 0px" },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      window.cancelAnimationFrame(raf);
    };
  }, [value, duration]);

  return (
    <span ref={ref} className="lm-count">
      <span className={live === null ? undefined : "invisible"}>{value}</span>
      {live !== null && (
        <span aria-hidden="true" className="lm-count__live">
          {live}
        </span>
      )}
    </span>
  );
}

/**
 * Drives the hero order slip. `step` runs 0..final and loops:
 * 0..words: the spoken line types itself in; then one step per slip line; then the "you confirmed" tag;
 * then the read-back footer; then the stamp (`final`), held before it starts again.
 * It starts at `final`, so the server render, reduced motion and a failed effect all show the finished slip.
 */
export function useSlipScene(words: number, lines: number): { step: number; final: number } {
  const final = words + lines + 3;
  const [step, setStep] = useState(final);

  useEffect(() => {
    if (typeof window === "undefined" || typeof document === "undefined" || prefersReducedMotion()) return;

    let current = final;
    let timer: number | undefined;
    const holdAfter = (s: number): number => {
      if (s >= final) return 2500; // finished slip
      if (s === 0) return 750; // mic is listening, nothing said yet
      if (s < words) return 190; // word by word
      if (s === words) return 520; // whole line heard
      if (s < words + lines) return 430; // slip lines
      if (s === words + lines) return 520; // last line, before "you confirmed"
      if (s === words + lines + 1) return 650; // tag shown
      return 850; // footer highlighted, before the stamp
    };
    const tick = (): void => {
      current = current >= final ? 0 : current + 1;
      setStep(current);
      timer = window.setTimeout(tick, holdAfter(current));
    };
    const onVisibility = (): void => {
      window.clearTimeout(timer);
      if (!document.hidden) timer = window.setTimeout(tick, holdAfter(current));
    };

    if (!document.hidden) timer = window.setTimeout(tick, 1400);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [final, words, lines]);

  return { step, final };
}
