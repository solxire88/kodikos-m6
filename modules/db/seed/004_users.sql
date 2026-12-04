-- Admin user for the dev site. No secret in this file: the seed runner (tools/seed.py)
-- hashes SEED_ADMIN_PASSWORD in the API's scrypt format and passes only the hash, as a
-- session setting. Skipped when no password is given. Never overwrites an existing user.
INSERT INTO app_user (site_id, username, password_hash, display_name, locale, role)
SELECT 'site-dev',
       coalesce(nullif(current_setting('barn.seed_admin_username', true), ''), 'admin'),
       current_setting('barn.seed_admin_password_hash', true),
       'Admin', 'ar', 'admin'
WHERE coalesce(current_setting('barn.seed_admin_password_hash', true), '') LIKE 'scrypt$%'
ON CONFLICT (username) DO NOTHING;
