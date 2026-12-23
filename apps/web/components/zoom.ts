import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { PointerEvent, RefObject } from "react";
import type { Bar } from "@/lib/types";

const MIN_BARS = 5;

/**
 * Sichtbarer Ausschnitt eines Charts: Bereich mit der Maus ziehen, mit zwei Fingern zoomen,
 * seitlich wischen zum Verschieben. Gemerkt werden Zeiten, damit neue Kurse nichts verrücken.
 */
export function useZoom(all: Bar[], svg: RefObject<SVGSVGElement | null>, plotWidth: number) {
  const [span, setSpan] = useState<{ from: number; to: number } | null>(null);
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  const wanted = useRef(0); // Anzahl Kerzen mit Nachkommastellen, damit auch kleine Bewegungen zählen
  const shift = useRef(0);
  const touches = useRef(new Map<number, number>());

  const inside = span ? all.filter((b) => Date.parse(b.time) >= span.from && Date.parse(b.time) <= span.to) : all;
  const zoomed = inside.length > 1 && inside.length < all.length;
  const bars = zoomed ? inside : all;
  const first = zoomed ? all.indexOf(bars[0]) : 0;

  /** Zeigt `count` Kerzen ab Nummer `from`. */
  function show(from: number, count: number) {
    const size = Math.min(all.length, Math.max(MIN_BARS, Math.round(count)));
    const start = Math.min(all.length - size, Math.max(0, Math.round(from)));
    setSpan(size === all.length ? null : { from: Date.parse(all[start].time), to: Date.parse(all[start + size - 1].time) });
  }

  /** `factor` unter 1 vergrößert. `at` ist die Stelle im Bild (0 bis 1), die stehen bleibt. */
  function zoom(factor: number, at = 0.5) {
    if (Math.abs(wanted.current - bars.length) >= 1) wanted.current = bars.length;
    wanted.current = Math.min(all.length, Math.max(MIN_BARS, wanted.current * factor));
    show(first + at * (bars.length - wanted.current), wanted.current);
  }

  const place = (clientX: number) => {
    const box = svg.current?.getBoundingClientRect();
    return box ? Math.min(1, Math.max(0, (clientX - box.left) / plotWidth)) : 0.5;
  };

  const onWheel = useEffectEvent((event: WheelEvent) => {
    // Zwei Finger auf dem Trackpad kommen als Mausrad mit ctrlKey an. Normales Scrollen bewegt weiter die Seite.
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      zoom(Math.exp(Math.max(-50, Math.min(50, event.deltaY)) * 0.01), place(event.clientX));
    } else if (zoomed && Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
      event.preventDefault();
      shift.current += (event.deltaX / plotWidth) * bars.length;
      const whole = Math.trunc(shift.current);
      shift.current -= whole;
      if (whole) show(first + whole, bars.length);
    }
  });

  useEffect(() => {
    const element = svg.current;
    // React meldet das Mausrad passiv an, dann ließe sich das Zoomen der ganzen Seite nicht verhindern.
    const listen = (event: WheelEvent) => onWheel(event);
    element?.addEventListener("wheel", listen, { passive: false });
    return () => element?.removeEventListener("wheel", listen);
  }, [svg]);

  function onPointerDown(event: PointerEvent, bar: number | null) {
    if (event.pointerType === "touch") {
      touches.current.set(event.pointerId, event.clientX);
    } else if (event.button === 0 && bar !== null) {
      event.currentTarget.setPointerCapture(event.pointerId);
      setDrag({ from: bar, to: bar });
    }
  }

  function onPointerMove(event: PointerEvent, bar: number | null) {
    const fingers = touches.current;
    if (fingers.has(event.pointerId)) {
      const distance = () => Math.max(20, Math.abs([...fingers.values()].reduce((a, b) => a - b)));
      const before = fingers.size === 2 ? distance() : 0;
      fingers.set(event.pointerId, event.clientX);
      if (before) zoom(before / distance(), place([...fingers.values()].reduce((a, b) => a + b) / 2));
    } else if (drag && bar !== null) {
      setDrag({ from: drag.from, to: bar });
    }
  }

  function onPointerEnd(event: PointerEvent) {
    touches.current.delete(event.pointerId);
    if (drag && event.type === "pointerup") {
      const [a, b] = [Math.min(drag.from, drag.to), Math.max(drag.from, drag.to)];
      if (b - a > 1) show(first + a, b - a + 1);
    }
    setDrag(null);
  }

  return { bars, zoomed, drag, zoom, reset: () => setSpan(null), canZoomIn: bars.length > MIN_BARS, onPointerDown, onPointerMove, onPointerEnd };
}
