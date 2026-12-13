import qrcode from "qrcode-generator";

/** Where the public demo lives. A laptop on localhost shows this address, so a phone can open the same app. */
export const PUBLIC_DEMO_URL = "https://earlyrx.metacache.in";

const LOCAL_HOST = /^(localhost|127\.0\.0\.1|\[::1\]|.*\.localhost|.*\.test)$/;

/** The address a phone should open: this site's own address when it is public, else the public demo. */
export function phoneUrl(loc: { protocol: string; hostname: string; origin: string } | undefined): string {
  if (!loc || loc.protocol !== "https:" || LOCAL_HOST.test(loc.hostname)) return PUBLIC_DEMO_URL;
  return loc.origin;
}

/** The QR code's dark squares as one SVG path, with the size of its grid. */
export function qrPath(text: string): { size: number; d: string } {
  const qr = qrcode(0, "M");
  qr.addData(text);
  qr.make();
  const n = qr.getModuleCount();
  let d = "";
  for (let r = 0; r < n; r += 1) for (let c = 0; c < n; c += 1) if (qr.isDark(r, c)) d += `M${c},${r}h1v1h-1z`;
  return { size: n, d };
}

/** "Scan to try it on your phone": a QR code to the live app, on a white card so it reads in both themes. */
export function QrToPhone({ className = "" }: { className?: string }) {
  const url = phoneUrl(typeof window === "undefined" ? undefined : window.location);
  const { size, d } = qrPath(url);
  const quiet = 3;
  return (
    <div className={`inline-flex items-center gap-4 rounded-lg bg-white p-3 text-[#16122B] shadow-2 ${className}`}>
      <svg
        role="img"
        aria-label={`QR code that opens ${url}`}
        viewBox={`${-quiet} ${-quiet} ${size + quiet * 2} ${size + quiet * 2}`}
        className="h-28 w-28 shrink-0"
        shapeRendering="crispEdges"
      >
        <rect x={-quiet} y={-quiet} width={size + quiet * 2} height={size + quiet * 2} fill="#fff" />
        <path d={d} fill="#000" />
      </svg>
      <p className="m-0 max-w-[16ch] text-sm leading-snug">
        <span className="block font-display text-lg font-semibold leading-tight">Try it on your phone</span>
        <span lang="hi" className="block">अपने फ़ोन पर आज़माइए</span>
        <span className="mono mt-1 block break-all text-xs">{url.replace(/^https:\/\//, "")}</span>
      </p>
    </div>
  );
}
