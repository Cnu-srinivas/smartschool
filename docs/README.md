# Smart School: Codebase Documentation

These docs describe the Smart School source tree in this folder. Smart School is a school ERP built by QDOCS on **PHP / CodeIgniter 3.1.13** with MySQL. The docs are for developers and functional consultants who will maintain, deploy or extend the system.

Everything here comes from reading the source code. Nothing was run. Statements the authors could not confirm are marked *unverified*, *uncertain* or *likely*. Code references use `file:line` and are relative to the repo root. Credentials, keys and personal data are redacted throughout.

## What the product is

Smart School manages one school, or several schools in SaaS mode. It has three parts:

- **Admin panel** (`application/controllers/admin/`), with the roles Super Admin, Admin, Teacher, Accountant, Librarian and Receptionist, plus custom roles.
- **Student and parent portal** (`application/controllers/user/`).
- **Public school website** (Front CMS), which includes online admission.

It covers these areas:
- students
- admissions
- academics
- attendance
- exams, including online exams
- homework and lesson plans
- fees, with 25 online payment gateways
- income, expense and payroll
- HR
- front office
- library and inventory
- transport and hostel
- communication by email, SMS and push notification
- chat
- calendar
- certificates and ID cards
- alumni
- reports
- a CMS website

## Tech stack at a glance

| Layer | What is used |
|---|---|
| Backend | PHP 7.x–8.x, CodeIgniter 3.1.13, about 150 controllers and 153 models |
| Database | MySQL/MariaDB, InnoDB, `utf8mb3`, 191 tables |
| Frontend | Server-rendered PHP views, Bootstrap 3 (AdminLTE), jQuery, DataTables, FullCalendar |
| PDF / files | mPDF 7, QR code, CSV import, local file storage (S3 only through an add-on) |
| Email / SMS / push | PHPMailer (SMTP), AWS SES, more than 10 SMS providers, Firebase Cloud Messaging |
| Payments | 25 gateways (PayPal, Stripe, Razorpay, Paytm, Paystack, Flutterwave, …) and Omnipay |
| Languages | 77 language folders, with right-to-left (RTL) support |

## Document index

### Platform
| # | Document | Covers |
|---|---|---|
| 01 | [Architecture](01-architecture.md) | Folder layout, how a request is handled, base controllers, libraries, config files |
| 02 | [Installation & deployment](02-installation-and-deployment.md) | Requirements, installer, cron jobs, backup and restore, updater, PHP 8 notes |
| 03 | [Auth, roles & permissions](03-auth-roles-permissions.md) | Login flows, password storage, RBAC, module toggles |
| 04 | [Add-ons, updates, SaaS & licensing](04-addons-updates-saas-licensing.md) | Add-on installer, licence checks, SaaS resource quotas |

### Database
| # | Document | Covers |
|---|---|---|
| 10 | [Database overview](10-database-overview.md) | Conventions, the academic-session model, settings, ER diagram |
| 11 | [All tables](11-database-tables.md) | All 191 tables grouped by module, with their relations |
| 12 | [Data flows](12-database-data-flows.md) | Admission → fees → payment, attendance, exams, payroll, promotion |

### Academic modules
| # | Document |
|---|---|
| 20 | [Students & online admission](20-module-students-admissions.md) |
| 21 | [Academics & attendance](21-module-academics-attendance.md) (includes the biometric device API) |
| 22 | [Examinations](22-module-examinations.md) (offline and online exams, grading formulas) |
| 23 | [Homework, lesson plan, content, certificates, ID cards, CV, alumni](23-module-homework-lessonplan-content-certificates.md) |

### Finance
| # | Document |
|---|---|
| 30 | [Fees](30-module-fees.md) |
| 31 | [Income, expense, payroll & currency](31-module-income-expense-payroll.md) |
| 32 | [Payment gateways](32-payment-gateways.md) (one table of all 25 gateways, with how each verifies payments) |
| 33 | [Finance reports](33-finance-reports.md) |

### Operations
| # | Document |
|---|---|
| 40 | [Human resource](40-module-human-resource.md) |
| 41 | [Front office](41-module-front-office.md) |
| 42 | [Library & inventory](42-module-library-inventory.md) |
| 43 | [Transport & hostel](43-module-transport-hostel.md) |
| 44 | [Calendar, chat, notifications, audit log](44-module-calendar-chat-notifications.md) |
| 45 | [Front CMS & public website](45-module-front-cms-public-website.md) |

### Portal & integrations
| # | Document |
|---|---|
| 50 | [Student & parent portal](50-student-parent-portal.md) |
| 51 | [Email, SMS & push notifications](51-communications-email-sms-push.md) |
| 52 | [External integrations & APIs](52-integrations-and-apis.md) (mobile app bootstrap, biometric, webhooks, Zoom, storage) |

### UI, settings & storage
| # | Document |
|---|---|
| 60 | [Frontend UI & themes](60-frontend-ui-and-themes.md) |
| 61 | [Internationalization](61-internationalization.md) |
| 62 | [System settings](62-system-settings.md) |
| 63 | [Reports catalog](63-reports-catalog.md) |
| 64 | [File storage & uploads](64-file-storage-and-uploads.md) |

## Important facts about this copy

1. **It cannot run as-is.** There is no `index.php` in the web root, although `.htaccess` sends every request to it. `config.php` still says `installed = false`. See [02](02-installation-and-deployment.md).
2. **It is a modified ("nulled") copy.** The licence checks were changed so they always pass (`config/license.php`, `core/MY_Controller.php`, `libraries/Auth.php`), so the vendor updater will not work. The review found no web shell or injected malware, and `system/` matches stock CodeIgniter 3.1.13 apart from small compatibility patches. See [04](04-addons-updates-saas-licensing.md).
3. **SaaS mode is switched on, but the quota calls are commented out.** No data is currently sent to `eminenterp.com`. See [04](04-addons-updates-saas-licensing.md).
4. **Add-on code is not included.** The Zoom, Google Meet, multi-branch, 2FA, CBSE, QR attendance and online course add-ons are absent; only the hooks that call them remain.
5. **No real personal data is on disk.** `backup/` and `temp/` are empty, `uploads/` holds only default images, and the install SQL contains only the schema and default settings.

## Security posture

The code has **serious security problems and should not be exposed to the internet** until they are fixed. Each module doc ends with a "Quirks and risks" section giving file and line references. The main themes are below.

| Theme | Where it is documented |
|---|---|
| Server-side permission checks are missing on many admin actions, and CSRF protection is off app-wide | 03, 30, 31, 40, 62, 63 |
| Student and parent portal: data from other students is reachable by changing IDs, and leftover admin functions can change or delete data | 50, 20, 42, 43 |
| Student and parent passwords are stored in plain text | 03, 10 |
| Several payment-gateway callbacks don't verify payments on the server | 32 |
| SQL built from request input in a number of models | 30, 40, 42, 44, 63 |
| Unvalidated file uploads, and no rule stops scripts running in `uploads/` | 22, 50, 64 |
| Secrets and service keys written directly in the source (these should be rotated) | 01, 51, 52 |
| Public, unauthenticated endpoints (cron, app, common, welcome) | 02, 50, 52 |
| Database deletes cascade widely, so one delete can wipe fees, attendance or staff | 10, 20, 40 |

## Functional bugs worth knowing

- Transport fee reminders never fire because of a hard-coded date in `Cron.php` ([30](30-module-fees.md), [02](02-installation-and-deployment.md)).
- The biometric API never saves student attendance ([21](21-module-academics-attendance.md)).
- Exam results are calculated in the view files, and the marksheet and result screen use different pass rules ([22](22-module-examinations.md)).
- `login_credential` notifications (new staff, CSV import, online admission) are never sent ([51](51-communications-email-sms-push.md)).
- The Income vs Expense report leaves out fee collections and payroll ([33](33-finance-reports.md)).
- The in-app language phrase editor writes to tables that don't exist ([61](61-internationalization.md)).
