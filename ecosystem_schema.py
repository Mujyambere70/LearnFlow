"""Private tables stay outside the legacy admin preview and CSV allowlist."""

SCHEMA = """
CREATE INDEX IF NOT EXISTS member_status_history ON audit(target,created,id)
 WHERE event IN ('member disabled','member enabled');
CREATE TABLE IF NOT EXISTS provider_blocks(
 uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 provider TEXT NOT NULL, PRIMARY KEY(uid,provider));
CREATE TABLE IF NOT EXISTS owner_routes(
 owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 provider TEXT NOT NULL,subject TEXT NOT NULL,
 PRIMARY KEY(owner_id,provider), UNIQUE(provider,subject),
 FOREIGN KEY(provider,subject) REFERENCES identities(provider,subject) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS login_help(
 uid TEXT PRIMARY KEY REFERENCES users ON DELETE CASCADE,
 ticket TEXT NOT NULL UNIQUE, requested BIGINT NOT NULL);
CREATE INDEX IF NOT EXISTS login_help_time ON login_help(requested);
CREATE TABLE IF NOT EXISTS password_resets(
 uid TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, expires BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS push_identity(
 id INTEGER PRIMARY KEY CHECK(id=1), protected_key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS provider_activity(
 provider TEXT PRIMARY KEY, verified BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS course_edits(
 cid TEXT PRIMARY KEY REFERENCES courses(id) ON DELETE CASCADE, version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS note_history_settings(
 nid TEXT PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
 uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, token TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS note_versions(
 nid TEXT NOT NULL REFERENCES note_history_settings(nid) ON DELETE CASCADE,
 revision INTEGER NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,updated BIGINT NOT NULL,
 PRIMARY KEY(nid,revision));
CREATE TABLE IF NOT EXISTS quiz_editions(
 receipt TEXT PRIMARY KEY REFERENCES audit(id) ON DELETE CASCADE,
 lid TEXT NOT NULL, edition TEXT NOT NULL, mistakes TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS quiz_edition ON quiz_editions(lid,edition);
CREATE TABLE IF NOT EXISTS tracks(id TEXT PRIMARY KEY, author TEXT NOT NULL REFERENCES users, title TEXT NOT NULL, published INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS stages(id TEXT PRIMARY KEY, track TEXT NOT NULL REFERENCES tracks, pos INTEGER NOT NULL, title TEXT NOT NULL, requirements TEXT NOT NULL, UNIQUE(track,pos));
CREATE TABLE IF NOT EXISTS journeys(uid TEXT REFERENCES users, track TEXT REFERENCES tracks, started BIGINT NOT NULL, PRIMARY KEY(uid,track));
CREATE TABLE IF NOT EXISTS badges(uid TEXT REFERENCES users, stage TEXT REFERENCES stages, earned BIGINT NOT NULL, PRIMARY KEY(uid,stage));
CREATE TABLE IF NOT EXISTS track_certs(id TEXT PRIMARY KEY,uid TEXT REFERENCES users, track TEXT REFERENCES tracks,learner TEXT NOT NULL,title TEXT NOT NULL, issued BIGINT NOT NULL, evidence TEXT NOT NULL, UNIQUE(uid,track));
CREATE TABLE IF NOT EXISTS rooms(id TEXT PRIMARY KEY,host TEXT NOT NULL REFERENCES users,title TEXT NOT NULL, invite TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS members(room TEXT REFERENCES rooms,uid TEXT REFERENCES users,joined BIGINT NOT NULL,blocked INTEGER NOT NULL, PRIMARY KEY(room,uid));
CREATE TABLE IF NOT EXISTS shares(id TEXT PRIMARY KEY,room TEXT REFERENCES rooms,uid TEXT REFERENCES users,kind TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,room TEXT REFERENCES rooms,title TEXT NOT NULL,brief TEXT NOT NULL,due BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS task_extensions(
 task TEXT PRIMARY KEY REFERENCES tasks ON DELETE CASCADE, previous_due BIGINT NOT NULL);
CREATE INDEX IF NOT EXISTS assignments_due ON tasks(due,room);
CREATE TABLE IF NOT EXISTS work(id TEXT PRIMARY KEY,task TEXT REFERENCES tasks,uid TEXT REFERENCES users,body TEXT NOT NULL,shared INTEGER NOT NULL,UNIQUE(task,uid));
CREATE TABLE IF NOT EXISTS feedback(work_id TEXT REFERENCES work ON DELETE CASCADE,uid TEXT REFERENCES users,accuracy INTEGER,clarity INTEGER,evidence INTEGER,comment TEXT NOT NULL,PRIMARY KEY(work_id,uid));
CREATE TABLE IF NOT EXISTS review_plans(
 uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('theory','code')), target TEXT NOT NULL,
 day TEXT NOT NULL, version TEXT NOT NULL, PRIMARY KEY(uid,kind,target));
CREATE INDEX IF NOT EXISTS review_plan_day ON review_plans(day,uid);
CREATE TABLE IF NOT EXISTS weekly_goals(
 uid TEXT PRIMARY KEY REFERENCES users ON DELETE CASCADE, minutes INTEGER NOT NULL CHECK(minutes BETWEEN 1 AND 10080));
CREATE TABLE IF NOT EXISTS personal_tasks(
 id TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
 title TEXT NOT NULL, day TEXT NOT NULL, completed BIGINT, revision INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS personal_schedule ON personal_tasks(uid,completed,day);
CREATE TABLE IF NOT EXISTS study_minutes(uid TEXT REFERENCES users,minute BIGINT NOT NULL,PRIMARY KEY(uid,minute));
CREATE TABLE IF NOT EXISTS recall_events(id TEXT PRIMARY KEY,uid TEXT REFERENCES users,stamp BIGINT NOT NULL,grade INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS quiz_events(id TEXT PRIMARY KEY,uid TEXT REFERENCES users,stamp BIGINT NOT NULL,passed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS portfolios(uid TEXT PRIMARY KEY REFERENCES users, headline TEXT NOT NULL, projects TEXT NOT NULL,languages TEXT NOT NULL, public_id TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS portfolio_links(
 uid TEXT PRIMARY KEY REFERENCES portfolios(uid) ON DELETE CASCADE,
 code TEXT UNIQUE NOT NULL, expires BIGINT NOT NULL, snapshot TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS portfolio_expiry ON portfolio_links(expires);
CREATE TABLE IF NOT EXISTS telegram_challenges(
 uid TEXT PRIMARY KEY REFERENCES users ON DELETE CASCADE,
 proof TEXT NOT NULL, expires BIGINT NOT NULL);

CREATE TABLE IF NOT EXISTS reminder_status(
 id INTEGER PRIMARY KEY CHECK(id=1), run_id TEXT NOT NULL, started BIGINT NOT NULL,
 completed BIGINT, processed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS preferences(uid TEXT REFERENCES users,channel TEXT NOT NULL,destination TEXT NOT NULL,token TEXT NOT NULL UNIQUE, PRIMARY KEY(uid,channel));
CREATE TABLE IF NOT EXISTS push_checks(
 token TEXT PRIMARY KEY REFERENCES preferences(token) ON DELETE CASCADE ON UPDATE CASCADE,
 proof TEXT NOT NULL, expires BIGINT NOT NULL, confirmed BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS planner_alerts(
 uid TEXT PRIMARY KEY, channel TEXT NOT NULL CHECK(channel='inapp'),
 FOREIGN KEY(uid,channel) REFERENCES preferences(uid,channel) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY,uid TEXT REFERENCES users,channel TEXT NOT NULL,event TEXT NOT NULL,body TEXT NOT NULL,state TEXT NOT NULL,attempts INTEGER NOT NULL,available BIGINT NOT NULL,lease TEXT,created BIGINT NOT NULL,seen INTEGER DEFAULT 0, UNIQUE(uid,channel,event));
CREATE INDEX IF NOT EXISTS unread_inbox ON outbox(uid,created,id)
 WHERE channel='inapp' AND state='sent' AND seen=0;
CREATE INDEX IF NOT EXISTS inbox_history ON outbox(uid,channel,state,created);
CREATE INDEX IF NOT EXISTS outbox_due ON outbox(state,available);
CREATE INDEX IF NOT EXISTS outbox_user ON outbox(uid,channel,created);
CREATE INDEX IF NOT EXISTS room_members ON members(uid,blocked);
CREATE INDEX IF NOT EXISTS room_tasks ON tasks(room,due);
CREATE INDEX IF NOT EXISTS room_shares ON shares(room);
CREATE INDEX IF NOT EXISTS recall_time ON recall_events(uid,stamp);
CREATE INDEX IF NOT EXISTS quiz_time ON quiz_events(stamp);
CREATE INDEX IF NOT EXISTS active_minutes ON study_minutes(minute,uid);
"""
