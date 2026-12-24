"""Transactional upgrade from the original three account roles."""

EXTRA = """profiles manager_grants page_rules cms_versions cms_heads media_assets
catalog_order problem_edits hidden_items""".split()
SCHEMA = """
CREATE TABLE IF NOT EXISTS owner_guard(id INTEGER PRIMARY KEY CHECK(id=1), n INTEGER NOT NULL CHECK(n>=0));
CREATE TABLE IF NOT EXISTS profiles(uid TEXT PRIMARY KEY REFERENCES users ON DELETE CASCADE, phone TEXT NOT NULL, bio TEXT NOT NULL, avatar TEXT NOT NULL, preference TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS manager_grants(uid TEXT REFERENCES users ON DELETE CASCADE, ability TEXT NOT NULL, expires BIGINT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(uid,ability));
CREATE TABLE IF NOT EXISTS page_rules(path TEXT PRIMARY KEY, ability TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cms_versions(id TEXT PRIMARY KEY, slot TEXT NOT NULL, lang TEXT NOT NULL, payload TEXT NOT NULL, actor TEXT NOT NULL, created BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS cms_heads(slot TEXT, lang TEXT, draft TEXT REFERENCES cms_versions, published TEXT REFERENCES cms_versions, PRIMARY KEY(slot,lang));
CREATE TABLE IF NOT EXISTS media_assets(slot TEXT PRIMARY KEY, filename TEXT UNIQUE NOT NULL, tags TEXT NOT NULL, content TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS catalog_order(kind TEXT, item TEXT, featured INTEGER NOT NULL, pos INTEGER NOT NULL, PRIMARY KEY(kind,item));
CREATE TABLE IF NOT EXISTS problem_edits(slug TEXT PRIMARY KEY, payload TEXT NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS hidden_items(kind TEXT, item TEXT, PRIMARY KEY(kind,item));
CREATE INDEX IF NOT EXISTS actor_events ON audit(actor,created);
CREATE INDEX IF NOT EXISTS cms_history ON cms_versions(slot,lang,created);
"""


def install(t, users_sql):
    if t.pg:
        old = t.one("""SELECT 1 FROM pg_constraint WHERE conrelid='users'::regclass
        AND conname='users_role_check' AND pg_get_constraintdef(oid) LIKE '%admin%'""")
        if old:
            t.run("ALTER TABLE users DROP CONSTRAINT users_role_check")
            t.run("UPDATE users SET role='manager' WHERE role='admin'")
            t.run(
                "ALTER TABLE users ADD CONSTRAINT users_role_check CHECK(role IN ('student','instructor','manager','owner'))"
            )
    else:
        old = (
            "'admin'"
            in t.one("SELECT sql FROM sqlite_master WHERE name='users'")["sql"]
        )
        if old:
            t.run(users_sql.replace("EXISTS users ", "EXISTS users_new "))
            t.run(
                """INSERT INTO users_new SELECT id,email,name,password,
                CASE WHEN role='admin' THEN 'manager' ELSE role END,active,otp,last_step,failed,locked FROM users"""
            )
            t.run("DROP TABLE users")
            t.run("ALTER TABLE users_new RENAME TO users")
            if t.one("PRAGMA foreign_key_check"):
                raise ValueError("Invalid reference during migration")
    if old:
        t.run(
            "DELETE FROM sessions WHERE uid IN (SELECT id FROM users WHERE role='manager')"
        )
        t.log("system", "Admin migration", "manager")
    t.run("""INSERT INTO owner_guard SELECT 1,count(*) FROM users
        WHERE role='owner' AND active=1 ON CONFLICT DO NOTHING""")
    # A conditional update serializes competing demotions even under READ COMMITTED.
    if t.pg:
        t.run(
            """CREATE OR REPLACE FUNCTION lf_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE delta integer:=0;
        BEGIN
          IF TG_TABLE_NAME='audit' OR TG_OP='TRUNCATE' THEN
            RAISE EXCEPTION 'immutable history or guarded users' USING ERRCODE='23514';
          END IF;
          IF TG_OP!='INSERT' AND OLD.role='owner' AND OLD.active=1 THEN delta:=-1; END IF;
          IF TG_OP!='DELETE' AND NEW.role='owner' AND NEW.active=1 THEN delta:=delta+1; END IF;
          IF delta!=0 THEN
            UPDATE owner_guard SET n=n+delta WHERE id=1 AND n+delta>0;
            IF NOT FOUND THEN RAISE EXCEPTION 'last owner' USING ERRCODE='23514'; END IF;
          END IF;
          RETURN NULL;
        END $$"""
        )
        for table, events, scope in [
            ("users", "INSERT OR DELETE OR UPDATE OF role,active", "ROW"),
            ("audit", "DELETE OR UPDATE", "ROW"),
            ("users", "TRUNCATE", "STATEMENT"),
            ("audit", "TRUNCATE", "STATEMENT"),
        ]:
            t.run(
                f"CREATE OR REPLACE TRIGGER lf_{table}_{scope} AFTER {events} ON {table} FOR EACH {scope} EXECUTE FUNCTION lf_guard()"
            )
    else:
        for event in ("UPDATE", "DELETE"):
            t.run(
                f"""CREATE TRIGGER IF NOT EXISTS protect_{event} BEFORE {event} ON audit
                BEGIN SELECT RAISE(ABORT,'immutable audit'); END"""
            )
        t.run("""CREATE TRIGGER IF NOT EXISTS immutable_id BEFORE INSERT ON audit
            WHEN EXISTS(SELECT 1 FROM audit WHERE id=NEW.id)
            BEGIN SELECT RAISE(ABORT,'immutable audit'); END""")
        # Trigger names and events come from this fixed list only.
        for event in ("INSERT", "UPDATE", "DELETE"):
            t.run(f"""CREATE TRIGGER IF NOT EXISTS owner_{event} AFTER {event} ON users
             BEGIN
               SELECT CASE WHEN (SELECT n FROM owner_guard WHERE id=1)>0 AND
               NOT EXISTS(SELECT 1 FROM users WHERE role='owner' AND active=1)
               THEN RAISE(ABORT,'last owner') END;
               UPDATE owner_guard SET n=(SELECT count(*) FROM users WHERE role='owner' AND active=1);
             END""")  # nosec B608
