import { NextRequest, NextResponse } from "next/server";
import { getSupabaseServerClient } from "@/lib/supabase-server";
import type { UserPreferences } from "@/lib/types";

const DEFAULT_PREFS: UserPreferences = {
  cv_summary:
    "Full-stack software engineer experienced with Python, TypeScript, React/Next.js, PostgreSQL, and cloud deployments.",
  target_roles: ["Software Engineer", "Full Stack Engineer"],
  locations: ["Jakarta", "Remote"],
  excluded_keywords: ["intern", "internship", "magang", "unpaid"],
  min_alert_score: 80,
};

export async function GET() {
  try {
    const supabase = getSupabaseServerClient();
    const { data, error } = await supabase
      .from("user_preferences")
      .select("id,cv_summary,target_roles,locations,excluded_keywords,min_alert_score,updated_at")
      .order("updated_at", { ascending: false })
      .limit(1)
      .maybeSingle();

    if (error) {
      return NextResponse.json({ error: error.message }, { status: 500 });
    }

    return NextResponse.json({ preferences: data ?? DEFAULT_PREFS });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Failed to load preferences";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}

export async function PUT(request: NextRequest) {
  try {
    const body = (await request.json()) as Partial<UserPreferences>;
    const payload = {
      cv_summary: (body.cv_summary ?? "").trim(),
      target_roles: Array.isArray(body.target_roles)
        ? body.target_roles.map((s) => s.trim()).filter(Boolean)
        : DEFAULT_PREFS.target_roles,
      locations: Array.isArray(body.locations)
        ? body.locations.map((s) => s.trim()).filter(Boolean)
        : DEFAULT_PREFS.locations,
      excluded_keywords: Array.isArray(body.excluded_keywords)
        ? body.excluded_keywords.map((s) => s.trim()).filter(Boolean)
        : [],
      min_alert_score: Math.min(100, Math.max(0, Number(body.min_alert_score ?? 80))),
      updated_at: new Date().toISOString(),
    };

    const supabase = getSupabaseServerClient();
    const { data: existing } = await supabase
      .from("user_preferences")
      .select("id")
      .order("updated_at", { ascending: false })
      .limit(1)
      .maybeSingle();

    let result;
    if (existing?.id) {
      result = await supabase
        .from("user_preferences")
        .update(payload)
        .eq("id", existing.id)
        .select("id,cv_summary,target_roles,locations,excluded_keywords,min_alert_score,updated_at")
        .single();
    } else {
      result = await supabase
        .from("user_preferences")
        .insert(payload)
        .select("id,cv_summary,target_roles,locations,excluded_keywords,min_alert_score,updated_at")
        .single();
    }

    if (result.error) {
      return NextResponse.json({ error: result.error.message }, { status: 500 });
    }

    return NextResponse.json({ preferences: result.data });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Failed to save preferences";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
