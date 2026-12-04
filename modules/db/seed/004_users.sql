-- Admin user for the dev site. No secret in this file: the seed runner (tools/seed.py)
-- passes SEED_ADMIN_PASSWORD as a session setting and it is hashed here with bcrypt.
-- Skipped when no password is given. Never overwrites an existing user.
INSERT INTO app_user (site_id, username, password_hash, display_name, locale, role)
SELECT 'site-dev',
       coalesce(nullif(current_setting('barn.seed_admin_username', true), ''), 'admin'),
       crypt(current_setting('barn.seed_admin_password', true), gen_salt('bf', 12)),
       'Admin', 'ar', 'admin'
WHERE coalesce(current_setting('barn.seed_admin_password', true), '') <> ''
ON CONFLICT (username) DO NOTHING;
