export type JobStatus = "new" | "saved" | "applied" | "rejected" | "archived";

export interface AIAnalysis {
  matched_skills?: string[];
  missing_skills?: string[];
  red_flags?: string[];
  summary?: string;
}

export interface Job {
  id: string;
  job_hash: string;
  title: string;
  company: string;
  location: string | null;
  source: string;
  apply_url: string;
  description: string | null;
  match_score: number | null;
  ai_analysis: AIAnalysis | null;
  status: JobStatus;
  notified: boolean;
  posted_at: string | null;
  created_at: string;
}

export interface UserPreferences {
  id?: string;
  cv_summary: string;
  target_roles: string[];
  locations: string[];
  excluded_keywords: string[];
  min_alert_score: number;
  updated_at?: string;
}

