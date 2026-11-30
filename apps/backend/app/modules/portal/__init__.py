"""Student / parent portal aggregation endpoints (phase 3).

Read-mostly: every function here checks the portal feature toggle and ownership
(``app.core.ownership``) and then calls other modules' services/repositories read-only.
Most portal endpoints live in their own modules (attendance, exams, fees, payments,
communications); this package only adds what the portal needs on top of them.
"""
