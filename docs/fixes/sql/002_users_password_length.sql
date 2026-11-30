-- 002_users_password_length.sql
-- Widen users.password so it can hold password_hash() values (bcrypt = 60 chars,
-- argon2 up to ~100). Required for student/parent password hashing (docs/fixes/02-auth-portal.md, AUTH-01).
--
-- Safe to run more than once. Existing plaintext values are kept; each one is
-- replaced with a hash the next time that user logs in successfully.
-- Take a database backup first.

ALTER TABLE `users` MODIFY `password` varchar(255) DEFAULT NULL;

-- Optional check (should print varchar(255)):
-- SHOW COLUMNS FROM `users` LIKE 'password';
