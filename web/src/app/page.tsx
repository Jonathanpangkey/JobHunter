"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  ExternalLink,
  MapPin,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { Job, JobStatus } from "@/lib/types";

type FilterKey = "all" | "high" | "saved" | "applied";

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "high", label: "High Match ≥ 80" },
  { key: "saved", label: "Saved" },
  { key: "applied", label: "Applied" },
];

function scoreBadgeStyle(score: number | null): string {
  if (score === null) return "bg-slate-800 text-slate-300 ring-slate-700";
  if (score >= 80) return "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40";
  if (score >= 60) return "bg-amber-500/15 text-amber-300 ring-amber-500/40";
  return "bg-rose-500/15 text-rose-300 ring-rose-500/40";
}

export default function DashboardPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const fetchJobs = useCallback(async (activeFilter: FilterKey) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/jobs?filter=${activeFilter}`, {
        cache: "no-store",
      });
      const data = (await res.json()) as { jobs?: Job[]; error?: string };
      if (!res.ok) {
        throw new Error(data.error || "Failed to load jobs");
      }
      setJobs(data.jobs ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load jobs");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchJobs(filter);
  }, [filter, fetchJobs]);

  async function updateStatus(jobId: string, status: JobStatus) {
    setUpdatingId(jobId);
    const previous = jobs;
    setJobs((curr) =>
      curr
        .map((j) => (j.id === jobId ? { ...j, status } : j))
        .filter((j) => (filter === "saved" || filter === "applied" ? j.status === filter : true))
    );

    try {
      const res = await fetch(`/api/jobs/${jobId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (!res.ok) {
        throw new Error("Failed to update status");
      }
    } catch {
      setJobs(previous);
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <main className="mx-auto max-w-4xl px-4 py-6">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {FILTERS.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => setFilter(item.key)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                filter === item.key
                  ? "bg-emerald-500 text-slate-950 shadow-sm"
                  : "bg-slate-900 text-slate-300 ring-1 ring-slate-800 hover:bg-slate-800"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => void fetchJobs(filter)}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300 ring-1 ring-slate-800 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="mb-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      {loading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-40 animate-pulse rounded-2xl border border-slate-800 bg-slate-900/60"
            />
          ))}
        </div>
      ) : jobs.length === 0 ? (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/50 p-8 text-center">
          <Sparkles className="mx-auto mb-2 h-8 w-8 text-slate-500" />
          <p className="text-sm font-medium text-slate-200">
            No jobs found for this filter yet.
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Run the Python scraper &amp; scorer or switch to another filter tab.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {jobs.map((job) => {
            const analysis = job.ai_analysis;
            const matched = analysis?.matched_skills ?? [];
            const missing = analysis?.missing_skills ?? [];
            const redFlags = analysis?.red_flags ?? [];

            return (
              <article
                key={job.id}
                className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 transition hover:border-slate-700 sm:p-5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-base font-semibold text-white sm:text-lg">
                      {job.title}
                    </h2>
                    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                      <span className="font-medium text-slate-200">{job.company}</span>
                      {job.location && (
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="h-3.5 w-3.5" />
                          {job.location}
                        </span>
                      )}
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] uppercase tracking-wide text-slate-300">
                        {job.source}
                      </span>
                    </div>
                  </div>

                  <div
                    className={`shrink-0 rounded-xl px-3 py-1.5 text-center ring-1 ${scoreBadgeStyle(
                      job.match_score
                    )}`}
                  >
                    <span className="block text-base font-bold leading-none">
                      {job.match_score !== null ? `${job.match_score}%` : "N/A"}
                    </span>
                    <span className="mt-0.5 block text-[10px] uppercase tracking-wider opacity-80">
                      Match
                    </span>
                  </div>
                </div>

                {analysis?.summary && (
                  <p className="mt-3 text-sm leading-relaxed text-slate-300">
                    {analysis.summary}
                  </p>
                )}

                {(matched.length > 0 || missing.length > 0) && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {matched.slice(0, 6).map((skill) => (
                      <span
                        key={`m-${skill}`}
                        className="rounded-md bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300 ring-1 ring-emerald-500/20"
                      >
                        + {skill}
                      </span>
                    ))}
                    {missing.slice(0, 4).map((skill) => (
                      <span
                        key={`x-${skill}`}
                        className="rounded-md bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400 ring-1 ring-slate-700"
                      >
                        - {skill}
                      </span>
                    ))}
                  </div>
                )}

                {redFlags.length > 0 && (
                  <div className="mt-3 flex items-start gap-2 rounded-xl bg-amber-500/10 px-3 py-2 text-xs text-amber-200 ring-1 ring-amber-500/20">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                    <span>{redFlags.join(" • ")}</span>
                  </div>
                )}

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      disabled={updatingId === job.id}
                      onClick={() => void updateStatus(job.id, "saved")}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                        job.status === "saved"
                          ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40"
                          : "bg-slate-800/80 text-slate-300 hover:bg-slate-800"
                      }`}
                    >
                      <Bookmark className="h-3.5 w-3.5" />
                      Save
                    </button>
                    <button
                      type="button"
                      disabled={updatingId === job.id}
                      onClick={() => void updateStatus(job.id, "applied")}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                        job.status === "applied"
                          ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40"
                          : "bg-slate-800/80 text-slate-300 hover:bg-slate-800"
                      }`}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Applied
                    </button>
                    <button
                      type="button"
                      disabled={updatingId === job.id}
                      onClick={() => void updateStatus(job.id, "rejected")}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                        job.status === "rejected"
                          ? "bg-rose-500/20 text-rose-300 ring-1 ring-rose-500/40"
                          : "bg-slate-800/80 text-slate-400 hover:bg-slate-800"
                      }`}
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Skip
                    </button>
                  </div>

                  <a
                    href={job.apply_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400"
                  >
                    Apply
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </main>
  );
}
