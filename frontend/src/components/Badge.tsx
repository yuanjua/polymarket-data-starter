interface Props {
  text: string;
  color?: "primary" | "cyan" | "emerald" | "amber" | "rose" | "purple";
}

const styles: Record<string, string> = {
  primary: "bg-primary/15 text-primary-light",
  cyan: "bg-accent-cyan/15 text-accent-cyan",
  emerald: "bg-accent-emerald/15 text-accent-emerald",
  amber: "bg-accent-amber/15 text-accent-amber",
  rose: "bg-accent-rose/15 text-accent-rose",
  purple: "bg-accent-purple/15 text-accent-purple",
};

export default function Badge({ text, color = "primary" }: Props) {
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${styles[color]}`}
    >
      {text}
    </span>
  );
}
