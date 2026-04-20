"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LayoutDashboard, Newspaper, Activity } from "lucide-react";

const links = [
  { href: "/", label: "Home", icon: LayoutDashboard },
  { href: "/market-overview", label: "Market Overview", icon: Activity },
  { href: "/news-desk", label: "News Desk", icon: Newspaper },
];

export default function Sidebar() {
  const path = usePathname();

  return (
    <aside className="fixed left-0 top-0 h-screen w-64 bg-bg-card border-r border-border flex flex-col z-40">
      <div className="p-6 border-b border-border">
        <Link href="/" className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-primary flex items-center justify-center">
            <Activity className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-text">Polymarket</h1>
            <p className="text-xs text-text-muted">Insights Platform</p>
          </div>
        </Link>
      </div>

      <nav className="flex-1 py-4 px-3 space-y-1 overflow-y-auto">
        {links.map(({ href, label, icon: Icon }) => {
          const active = path === href;
          return (
            <Link key={href} href={href} className={`
              flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-all duration-200
              ${active ? "bg-primary/15 text-primary-light glow-primary" : "text-text-muted hover:bg-bg-hover hover:text-text"}
            `}>
              <Icon className={`w-[18px] h-[18px] ${active ? "text-primary-light" : ""}`} />
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="p-4 border-t border-border">
        <div className="flex items-center gap-2 text-xs text-text-faint">
          <div className="w-2 h-2 rounded-full bg-accent-emerald animate-pulse" />
          Live Data
        </div>
      </div>
    </aside>
  );
}
