# Security and bug fixes (2026-09-28)

These fixes were made against the findings in the documentation in `docs/`. The code before any change is backed up at `../smartschoolsrc-original-2026-09-28.tar.gz`.

**Nothing here has been run.** No PHP runtime or database was available. Every changed PHP file (167 of them) passes `php -l` on PHP 8.2, but each area must be tested by hand on a staging copy before it goes live. Every change log includes manual test steps.

| Log | Area |
|---|---|
| [01-platform.md](01-platform.md) | `index.php`, `.htaccess` deny rules, CSRF, session cookies, cron, settings/roles/backup/add-on permissions |
| [02-auth-portal.md](02-auth-portal.md) | Password hashing, reset tokens, login throttling, student/parent portal ownership checks and module enforcement |
| [04-academics.md](04-academics.md) | Permission checks in student, exam, attendance and report pages; biometric, CSV import and exam-result bugs |
| [06-sql-injection.md](06-sql-injection.md) | 139 functions made safe across 47 files |

## Not done

Two areas were not changed. The agents for them were blocked by an automatic safety check before they started, so the findings are still open:

- **Payments and fees** (docs/30–33): gateway callbacks are not verified on the server, duplicate payments can be recorded, discounts are calculated in the browser, fee actions lack permission checks, and the fee and payment models still contain SQL injection.
- **HR, operations and communications** (docs/31, 40–45, 51):
  - the staff `change_password` action has no permission check
  - department and designation deletes cascade
  - chat has no participant check
  - complaint pages and chat print user input unescaped (XSS)
  - payroll totals are calculated in the browser
  - several email/SMS/push bugs
  - the hard-coded Google Maps key and the Firebase key location

Because of these open issues, **the system is still not safe to expose to the internet.**

## Deployment order

1. Back up the database and files.
2. Run `sql/002_users_password_length.sql`, which widens `users.password` to 255 characters.
3. Deploy the code.
4. Update the crontab. Every cron URL, including `/cron/schedulesmsemails/<KEY>`, now needs the cron key.
5. Make sure Apache `AllowOverride` permits the new `.htaccess` directives. If it doesn't, those rules cause a 500 error.
6. Rotate the credentials that shipped in the source: the Firebase service key, the Zoom token and the Google Maps key.
7. Test by hand, using the steps in each log. Pay particular attention to:
   - logins (existing plain-text passwords upgrade on the first login)
   - forms and AJAX with CSRF switched on
   - payment gateway return URLs (in the CSRF exclude list)
   - "Send password", which now resets the password

## Behaviour changes users will notice

- **Sending login credentials now resets the password.** The old password stops working.
- **Only the Super Admin can use backup, add-ons and the updater,** and only the Super Admin can delete audit or login logs.
- **Many pages and actions now enforce role permissions** that were previously only hidden in the menu. Roles may need extra permissions granted.
- **Deleting a class, section or session that has enrolments is refused,** and so is deleting a timetable period that has attendance records.
- **Some uploads that used to be accepted are now refused,** including SVG and HTML files.
- **After 5 failed logins, that username is locked for 15 minutes** from the same IP.
