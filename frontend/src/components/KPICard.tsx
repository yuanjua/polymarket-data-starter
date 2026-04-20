interface Props {
  label: string;
  value: string;
  delta?: string;
  deltaColor?: "emerald" | "rose" | "amber" | "muted";
  accent?: string;
}

const colors: Record<string, string> = {
  emerald: "text-accent-emerald",
  rose: "text-accent-rose",
  amber: "text-accent-amber",
  muted: "text-text-muted",
};

export default function KPICard({ label, value, delta, deltaColor = "muted", accent }: Props) {
  return (
    <div className="glass rounded-xl p-5 relative overflow-hidden group hover:glow-primary transition-shadow duration-300">
      {accent && (
        <div
          className="absolute top-0 left-0 w-full h-[2px]"
          style={{ background: `linear-gradient(90deg, ${accent}, transparent)` }}
        />
      )}
      <p className="text-text-muted text-xs font-medium uppercase tracking-wider mb-2">
        {label}
      </p>
      <p className="text-2xl font-bold text-text tracking-tight">{value}</p>
      {delta && (
        <p className={`text-xs font-medium mt-1 ${colors[deltaColor]}`}>{delta}</p>
      )}
    </div>
  );
}
