"use client";

import React from "react";
import Link from "next/link";
import { ShieldAlert, ArrowLeft } from "lucide-react";
import { useApp } from "@/context/AppContext";

interface AdminRouteGuardProps {
  title: string;
  children: React.ReactNode;
}

export function AdminRouteGuard({ title, children }: AdminRouteGuardProps) {
  const { user, isLoading } = useApp();

  if (isLoading) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-950 p-6 text-xs text-slate-400">
        Verifying administrator authorization for {title}...
      </div>
    );
  }

  if (!user || user.role !== "Administrator") {
    return (
      <div
        data-testid="admin-route-denied"
        className="rounded-xl border border-rose-800/70 bg-rose-950/20 p-6 max-w-xl mx-auto mt-8 space-y-3"
      >
        <div className="flex items-center gap-2 text-rose-300 font-semibold text-sm">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>Administrator Access Required</span>
        </div>
        <p className="text-xs text-slate-300">
          Your current role (<strong>{user?.role || "Unauthenticated"}</strong>) does not have
          permission to access <strong>{title}</strong>.
        </p>
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/60 hover:text-cyan-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Return to Mission Control</span>
        </Link>
      </div>
    );
  }

  return <>{children}</>;
}
