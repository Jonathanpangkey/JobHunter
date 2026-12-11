"use client";

import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import type { UserPreferences } from "@/lib/types";

export default function SettingsPage() {
  const [cvSummary, setCvSummary] = useState("");
  const [targetRoles, setTargetRoles] = useState("");
  const [locations, setLocations] = useState("");
  const [excludedKeywords, setExcludedKeywords] = useState("");
  const [minAlertScore, setMinAlertScore] = useState(80);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const res = await fetch("/api/preferences", { cache: "no-store" });
        const data = (await res.json()) as {
          preferences?: UserPreferences;
          error?: string;
        };
        if (!res.ok) throw new Error(data.error || "Failed to load preferences");
        if (data.preferences) {
          setCvSummary(data.preferences.cv_summary || "");
          setTargetRoles((data.preferences.target_roles || []).join(", "));
          setLocations((data.preferences.locations || []).join(", "));
          setExcludedKeywords((data.preferences.excluded_keywords || []).join(", "));
          setMinAlertScore(data.preferences.min_alert_score ?? 80);
        }
      } catch (err) {
        setMessage({
          type: "err",
          text: err instanceof Error ? err.message : "Failed to load preferences",
        });
      } finally {
        setLoading(false);
      }
    }
    void load();
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const payload = {
        cv_summary: cvSummary,
        target_roles: targetRoles
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        locations: locations
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        excluded_keywords: excludedKeywords
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        min_alert_score: Number(minAlertScore),
      };

      const res = await fetch("/api/preferences", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = (await res.json()) as { error?: string };
      if (!res.ok) throw new Error(data.error || "Failed to save preferences");

      setMessage({ type: "ok", text: "Preferences saved to Supabase." });
    } catch (err) {
      setMessage({
        type: "err",
        text: err instanceof Error ? err.message : "Failed to save preferences",
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="mx-auto max-w-2xl px-4 py-6">
      <div className="mb-6">
        <h1 className="text-xl font-semibold text-white">Search Profile &amp; Preferences</h1>
        <p className="mt-1 text-sm text-slate-400">
          Update your CV summary, target roles, and alert threshold without editing code.
        </p>
      </div>

      {message && (
        <div
          className={`mb-4 rounded-xl border p-3.5 text-sm ${
            message.type === "ok"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/30 bg-rose-500/10 text-rose-200"
          }`}
        >
          {message.text}
        </div>
      )}

      {loading ? (
        <div className="h-72 animate-pulse rounded-2xl border border-slate-800 bg-slate-900/60" />
      ) : (
        <form
          onSubmit={(e) => void handleSave(e)}
          className="space-y-5 rounded-2xl border border-slate-800 bg-slate-900/70 p-5"
        >
          <div>
            <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-300">
              CV / Profile Summary
            </label>
            <textarea
              rows={5}
              value={cvSummary}
              onChange={(e) => setCvSummary(e.target.value)}
              placeholder="Describe your years of experience, core tech stack, and domain..."
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-300">
              Target Roles (comma-separated)
            </label>
            <input
              type="text"
              value={targetRoles}
              onChange={(e) => setTargetRoles(e.target.value)}
              placeholder="Software Engineer, Full Stack Engineer"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-300">
              Locations (comma-separated)
            </label>
            <input
              type="text"
              value={locations}
              onChange={(e) => setLocations(e.target.value)}
              placeholder="Jakarta, Remote"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium uppercase tracking-wider text-slate-300">
              Excluded Keywords (comma-separated)
            </label>
            <input
              type="text"
              value={excludedKeywords}
              onChange={(e) => setExcludedKeywords(e.target.value)}
              placeholder="intern, internship, magang, unpaid"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label className="text-xs font-medium uppercase tracking-wider text-slate-300">
                Minimum Alert Score
              </label>
              <span className="text-sm font-bold text-emerald-400">{minAlertScore}%</span>
            </div>
            <input
              type="range"
              min={50}
              max={95}
              step={5}
              value={minAlertScore}
              onChange={(e) => setMinAlertScore(Number(e.target.value))}
              className="w-full accent-emerald-500"
            />
          </div>

          <button
            type="submit"
            disabled={saving}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            {saving ? "Saving..." : "Save Preferences"}
          </button>
        </form>
      )}
    </main>
  );
}

