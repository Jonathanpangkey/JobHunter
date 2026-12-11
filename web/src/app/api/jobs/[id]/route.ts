import { NextRequest, NextResponse } from "next/server";
import { getSupabaseServerClient } from "@/lib/supabase-server";
import type { JobStatus } from "@/lib/types";

const ALLOWED_STATUSES: ReadonlySet<JobStatus> = new Set([
  "new",
  "saved",
  "applied",
  "rejected",
  "archived",
]);

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  try {
    const { id } = await context.params;
    const body = (await request.json()) as { status?: JobStatus };
    const status = body.status;

    if (!status || !ALLOWED_STATUSES.has(status)) {
      return NextResponse.json({ error: "Invalid status value" }, { status: 400 });
    }

    const supabase = getSupabaseServerClient();
    const { data, error } = await supabase
      .from("jobs")
      .update({ status })
      .eq("id", id)
      .select("id,status")
      .single();

    if (error) {
      return NextResponse.json({ error: error.message }, { status: 500 });
    }

    return NextResponse.json({ job: data });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Failed to update job status";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}

