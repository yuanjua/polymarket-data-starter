import { ReactNode } from "react";

interface Props {
  title: string;
  children: ReactNode;
  className?: string;
}

export default function ChartCard({ title, children, className = "" }: Props) {
  return (
    <div className={`glass rounded-xl p-5 ${className}`}>
      <h3 className="text-sm font-medium text-text-muted mb-4">{title}</h3>
      {children}
    </div>
  );
}
