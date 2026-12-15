-- Student Life OS. Run once on a fresh student_life schema.
-- No Alembic, no automatic table creation, no changes to existing application schemas.
CREATE SCHEMA student_life;
REVOKE ALL ON SCHEMA student_life FROM PUBLIC;

CREATE TABLE student_life.users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name varchar(120) NOT NULL,
    timezone varchar(80) NOT NULL DEFAULT 'Asia/Dhaka',
    wake_time time NOT NULL DEFAULT '07:00',
    sleep_time time NOT NULL DEFAULT '23:00',
    goals jsonb NOT NULL DEFAULT '[]',
    state_version integer NOT NULL DEFAULT 0 CHECK (state_version >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (wake_time < sleep_time),
    CHECK (jsonb_typeof(goals) = 'array')
);
CREATE TABLE student_life.sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    token_hash text NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_sessions_user_id ON student_life.sessions(user_id);
CREATE INDEX ix_sessions_expires_at ON student_life.sessions(expires_at);

CREATE TABLE student_life.courses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    code varchar(30) NOT NULL,
    title varchar(160) NOT NULL,
    colour varchar(7) NOT NULL DEFAULT '#226447' CHECK (colour ~ '^#[0-9A-Fa-f]{6}$'),
    archived_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, id)
);
CREATE INDEX ix_courses_user_id ON student_life.courses(user_id);
CREATE UNIQUE INDEX uq_active_course_code ON student_life.courses(user_id, lower(code)) WHERE archived_at IS NULL;
CREATE TABLE student_life.class_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id uuid NOT NULL REFERENCES student_life.courses(id) ON DELETE CASCADE,
    weekday integer NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_time time NOT NULL,
    end_time time NOT NULL,
    room varchar(120) NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (start_time < end_time)
);
CREATE INDEX ix_class_sessions_course_id ON student_life.class_sessions(course_id);

CREATE TABLE student_life.assignments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    course_id uuid NOT NULL,
    title varchar(200) NOT NULL,
    description text NOT NULL DEFAULT '',
    type varchar(20) NOT NULL DEFAULT 'assignment' CHECK (type IN ('assignment','quiz','class_test','project','lab_report')),
    due_at timestamptz NOT NULL,
    estimated_minutes integer NOT NULL CHECK (estimated_minutes BETWEEN 10 AND 1440 AND estimated_minutes % 10 = 0),
    priority integer NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),
    status varchar(20) NOT NULL DEFAULT 'not_started' CHECK (status IN ('not_started','in_progress','done')),
    archived_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (user_id,course_id) REFERENCES student_life.courses(user_id,id)
);
CREATE INDEX ix_assignments_user_due ON student_life.assignments(user_id,due_at) WHERE archived_at IS NULL;
CREATE INDEX ix_assignments_course_id ON student_life.assignments(course_id);

CREATE TABLE student_life.state_snapshots (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    plan_date date NOT NULL,
    state_version integer NOT NULL,
    state_json jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_state_snapshots_user_date ON student_life.state_snapshots(user_id,plan_date);
CREATE TABLE student_life.planner_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    snapshot_id uuid NOT NULL REFERENCES student_life.state_snapshots(id),
    status varchar(20) NOT NULL DEFAULT 'generating' CHECK (status IN ('generating','succeeded','failed','stale','expired')),
    model varchar(240) NOT NULL DEFAULT '',
    prompt_version varchar(30) NOT NULL DEFAULT 'daily-plan-v1',
    lease_expires_at timestamptz NOT NULL,
    latency_ms integer,
    input_tokens integer,
    output_tokens integer,
    validation_result text,
    error_category varchar(60),
    finished_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_planner_runs_user_status ON student_life.planner_runs(user_id,status);
CREATE TABLE student_life.daily_plans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    plan_date date NOT NULL,
    source varchar(10) NOT NULL DEFAULT 'basic' CHECK (source IN ('ai','basic')),
    status varchar(20) NOT NULL DEFAULT 'empty' CHECK (status IN ('empty','generating','ready','failed')),
    explanation text NOT NULL DEFAULT '',
    generation_count integer NOT NULL DEFAULT 0 CHECK (generation_count >= 0),
    needs_regeneration boolean NOT NULL DEFAULT true,
    generated_at timestamptz,
    active_run_id uuid REFERENCES student_life.planner_runs(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(user_id,plan_date)
);
CREATE TABLE student_life.quests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_id uuid NOT NULL REFERENCES student_life.daily_plans(id) ON DELETE CASCADE,
    assignment_id uuid NOT NULL REFERENCES student_life.assignments(id),
    run_id uuid NOT NULL REFERENCES student_life.planner_runs(id),
    title varchar(200) NOT NULL,
    description text NOT NULL,
    reason text NOT NULL,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    duration_minutes integer NOT NULL CHECK (duration_minutes BETWEEN 10 AND 60 AND duration_minutes % 10 = 0),
    difficulty integer NOT NULL CHECK (difficulty BETWEEN 1 AND 3),
    xp_reward integer NOT NULL CHECK (xp_reward = 10 * ((duration_minutes + 29) / 30)),
    status varchar(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','completed','skipped','cancelled','missed')),
    completed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (ends_at = starts_at + duration_minutes * interval '1 minute'),
    CHECK ((status = 'completed') = (completed_at IS NOT NULL))
);
CREATE INDEX ix_quests_plan_status ON student_life.quests(plan_id,status);
CREATE INDEX ix_quests_assignment_id ON student_life.quests(assignment_id);
CREATE TABLE student_life.xp_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES student_life.users(id) ON DELETE CASCADE,
    quest_id uuid NOT NULL UNIQUE REFERENCES student_life.quests(id),
    amount integer NOT NULL CHECK (amount > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_xp_events_user_id ON student_life.xp_events(user_id);

-- Tables are private to the backend. No anon/authenticated Data API policies.
ALTER TABLE student_life.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.courses ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.class_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.state_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.planner_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.daily_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.quests ENABLE ROW LEVEL SECURITY;
ALTER TABLE student_life.xp_events ENABLE ROW LEVEL SECURITY;