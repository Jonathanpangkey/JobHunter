import { NextRequest, NextResponse } from "next/server";
import { getSupabaseServerClient } from "@/lib/supabase-server";

export async function GET(request: NextRequest) {
  try {
    const supabase = getSupabaseServerClient();
    const { searchParams } = new URL(request.url);
    const filter = searchParams.get("filter") || "all";
    const minScoreParam = Number(searchParams.get("minScore") || "80");

    let query = supabase
      .from("jobs")
      .select(
        "id,job_hash,title,company,location,source,apply_url,description,match_score,ai_analysis,status,notified,posted_at,created_at"
      )
      .order("match_score", { ascending: false, nullsFirst: false })
      .order("created_at", { ascending: false })
      .limit(100);

    if (filter === "high") {
      query = query.gte("match_score", Number.isNaN(minScoreParam) ? 80 : minScoreParam);
    } else if (filter === "saved" || filter === "applied" || filter === "new" || filter === "rejected") {
      query = query.eq("status", filter);
    } else {
      query = query.neq("status", "archived");
    }

    const { data, error } = await query;
    if (error) {
      return NextResponse.json({ error: error.message }, { status: 500 });
    }

    return NextResponse.json({ jobs: data ?? [] });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Failed to load jobs";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
