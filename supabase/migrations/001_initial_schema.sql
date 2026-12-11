-- AI Job Hunter PWA - Initial Database Schema (Sprint 1)
-- Target: Supabase (PostgreSQL)

-- Enable pgcrypto if not already enabled (for gen_random_uuid)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Menyimpan konfigurasi & profil CV pengguna
CREATE TABLE IF NOT EXISTS user_preferences (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  cv_summary TEXT NOT NULL DEFAULT '',
  target_roles TEXT[] NOT NULL DEFAULT ARRAY['Software Engineer'],
  locations TEXT[] NOT NULL DEFAULT ARRAY['Jakarta', 'Remote'],
  excluded_keywords TEXT[] DEFAULT ARRAY['intern', 'internship', 'magang', 'unpaid'],
  min_alert_score INT DEFAULT 80 CHECK (min_alert_score >= 0 AND min_alert_score <= 100),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Menyimpan lowongan unik & hasil analisis AI
CREATE TABLE IF NOT EXISTS jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  job_hash TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL,
  company TEXT NOT NULL,
  location TEXT,
  source TEXT NOT NULL,
  apply_url TEXT NOT NULL,
  description TEXT,
  match_score INT CHECK (match_score IS NULL OR (match_score >= 0 AND match_score <= 100)),
  ai_analysis JSONB, -- { matched_skills, missing_skills, red_flags, summary }
  status TEXT DEFAULT 'new' CHECK (status IN ('new', 'saved', 'applied', 'rejected', 'archived')),
  notified BOOLEAN DEFAULT FALSE,
  posted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Menyimpan endpoint push notification perangkat (HP/Desktop)
CREATE TABLE IF NOT EXISTS push_subscriptions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  endpoint TEXT UNIQUE NOT NULL,
  p256dh TEXT NOT NULL,
  auth TEXT NOT NULL,
  user_agent TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes for common dashboard & worker queries
CREATE INDEX IF NOT EXISTS idx_jobs_match_score_created
  ON jobs (match_score DESC NULLS LAST, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_jobs_status
  ON jobs (status);

CREATE INDEX IF NOT EXISTS idx_jobs_unscored
  ON jobs (created_at DESC)
  WHERE match_score IS NULL;

CREATE INDEX IF NOT EXISTS idx_jobs_unnotified
  ON jobs (match_score DESC)
  WHERE notified = FALSE AND match_score IS NOT NULL;

-- Row Level Security (RLS) - NFR 1.4
-- Service role key (used by GitHub Actions worker) bypasses RLS automatically.
-- For single-user personal MVP, enable RLS and restrict anon access until auth/app policies are configured in Sprint 3.
ALTER TABLE user_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE push_subscriptions ENABLE ROW LEVEL SECURITY;

-- Authenticated user policies (for Supabase Auth in Sprint 3+)
CREATE POLICY "Authenticated users can manage user_preferences"
  ON user_preferences FOR ALL
  TO authenticated
  USING (true)
  WITH CHECK (true);

CREATE POLICY "Authenticated users can manage jobs"
  ON jobs FOR ALL
  TO authenticated
  USING (true)
  WITH CHECK (true);

CREATE POLICY "Authenticated users can manage push_subscriptions"
  ON push_subscriptions FOR ALL
  TO authenticated
  USING (true)
  WITH CHECK (true);

-- Seed a default preferences row if table is empty
INSERT INTO user_preferences (cv_summary, target_roles, locations, excluded_keywords, min_alert_score)
SELECT
  'Full-stack software engineer experienced with Python, TypeScript, React/Next.js, PostgreSQL, and cloud deployments.',
  ARRAY['Software Engineer', 'Full Stack Engineer'],
  ARRAY['Jakarta', 'Remote'],
  ARRAY['intern', 'internship', 'magang', 'unpaid'],
  80
WHERE NOT EXISTS (SELECT 1 FROM user_preferences);

