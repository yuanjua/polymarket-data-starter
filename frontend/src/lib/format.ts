export function fmtUsd(n: number): string {
  if (n >= 1e9) return `$${(n / 1e9).toFixed(1)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

export function fmtPct(n: number, signed = false): string {
  const s = (n * 100).toFixed(1) + "%";
  return signed && n > 0 ? `+${s}` : s;
}

export function fmtNum(n: number): string {
  return n.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

export function changeColor(n: number): string {
  if (n > 0) return "text-accent-emerald";
  if (n < 0) return "text-accent-rose";
  return "text-text-muted";
}

export function changeBg(n: number): string {
  if (n > 0) return "bg-accent-emerald/10 text-accent-emerald";
  if (n < 0) return "bg-accent-rose/10 text-accent-rose";
  return "bg-bg-elevated text-text-muted";
}
