-- Team Comp Manager - Supabase schema
-- Source: spec.md section 4 (Database Schema)
-- Includes RLS policies (directory structure notes "Database tables and RLS policies")

-- 1. Players table (linked to Supabase Auth Discord provider)
create table players (
  discord_id text primary key,
  username text not null,
  avatar_url text,
  is_shotcaller boolean default false,
  ctas_attended int default 0,
  created_at timestamptz default now()
);

-- 2. Member preferred weapons: ordered list, index = priority (0 = top pick).
--    Canonical catalog names, no duplicates (enforced in POST /profile/save;
--    duplicates are rejected with 400, the profile UI blocks them live).
create table player_builds (
  discord_id text primary key references players(discord_id) on delete cascade,
  weapons text[] not null default '{}',
  updated_at timestamptz default now()
);

-- Existing databases (pre-weapons array): run once --
-- alter table player_builds add column if not exists weapons text[] not null default '{}';
-- Backfill from the old choice_1..3 columns: skip null/empty, dedupe
-- keep-first (case-insensitive), preserve choice order as priority:
-- update player_builds pb set weapons = coalesce((
--   select array_agg(c order by o) from (
--     select distinct on (lower(c)) c, o
--     from unnest(array[pb.choice_1, pb.choice_2, pb.choice_3])
--       with ordinality as t(c, o)
--     where c is not null and btrim(c) <> ''
--     order by lower(c), o) s), '{}');
-- After the app version reading only `weapons` is deployed and verified:
-- alter table player_builds drop column choice_1, drop column choice_2, drop column choice_3;

-- 3. Reusable comp templates
create table comp_presets (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  slots jsonb not null -- e.g. ["Heavy Mace", "Locus", "Hallowfall", "Permafrost"]
);

-- 4. CTA Events
create table events (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  description text,
  mass_time timestamptz not null,
  created_by text references players(discord_id),
  roster jsonb not null, -- list of dicts: {"slot_idx": 0, "weapon": "...", "discord_id": null, "locked": false}
  is_completed boolean default false,
  reminder_sent_at timestamptz, -- set by GET /api/reminders after the 1h-before ping (idempotency)
  created_at timestamptz default now()
);

-- Existing databases (pre-description / pre-reminder columns): run once --
-- alter table events add column if not exists description text;
-- alter table events add column if not exists reminder_sent_at timestamptz;

-- 5. Event Signups
create table event_signups (
  event_id uuid references events(id) on delete cascade,
  discord_id text references players(discord_id) on delete cascade,
  signed_up_at timestamptz default now(),
  primary key (event_id, discord_id)
);

-- Row Level Security
-- Enable RLS on all tables. Writes go through the service role (bypasses RLS);
-- reads are currently open (true) to keep the app functional at zero cost.
alter table players enable row level security;
alter table player_builds enable row level security;
alter table comp_presets enable row level security;
alter table events enable row level security;
alter table event_signups enable row level security;

create policy "players_select_all" on players for select using (true);
create policy "player_builds_select_all" on player_builds for select using (true);
create policy "comp_presets_select_all" on comp_presets for select using (true);
create policy "events_select_all" on events for select using (true);
create policy "event_signups_select_all" on event_signups for select using (true);
