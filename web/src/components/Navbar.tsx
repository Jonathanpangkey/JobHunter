"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Briefcase, Settings } from "lucide-react";
import { PushSubscribeButton } from "@/components/PushSubscribeButton";

export function Navbar() {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-3">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30">
            <Briefcase className="h-5 w-5" />
          </div>
          <div>
            <span className="block text-sm font-semibold tracking-tight text-white">
              AI Job Hunter
            </span>
            <span className="block text-[11px] text-slate-400">
              Personal Job Matcher
            </span>
          </div>
        </Link>

        <nav className="flex items-center gap-1.5">
          <PushSubscribeButton />
          <Link
            href="/"
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              pathname === "/"
                ? "bg-slate-800 text-white"
                : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
            }`}
          >
            Jobs
          </Link>
          <Link
            href="/settings"
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              pathname === "/settings"
                ? "bg-slate-800 text-white"
                : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
            }`}
          >
            <Settings className="h-4 w-4" />
            <span>Settings</span>
          </Link>
        </nav>
      </div>
    </header>
  );
}

