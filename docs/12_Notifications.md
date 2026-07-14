# Module 12: Notifications

## What was built
- `app/modules/notifications/{models,providers,router}.py` — `Notification` ORM, a swappable channel-provider interface, and `GET /notifications` / `PATCH /notifications/{id}/read` endpoints.
- `app/workers/celery_app.py` — Celery app with a `dispatch_notification` task (queued alternative to inline dispatch) and `run_sla_escalation_sweep`, scheduled every 15 minutes via Celery beat — the automated leg of Module 1's lifecycle ("if complaint exceeds SLA → automatically escalates to Commissioner").

## Key decisions
- **One provider interface, all channels currently route to a console/log provider.** `ConsoleNotificationProvider` is what's active — honest about the fact that no real SMS/email credentials exist in this environment. `get_provider_for_channel` is the entire integration surface for plugging in Twilio/SES/FCM later; call sites (complaint submission, worker-arrival OTP, assignment) never change.
- **A notification failure never breaks the caller's workflow.** `NotificationProvider.send` is documented to never raise — it returns `False` on failure, and `NotificationService.notify` records `status="FAILED"` rather than propagating an exception up into, say, complaint submission.
- **The SLA escalation sweep has an honest gap, not a guessed fix.** `run_sla_escalation_sweep` correctly finds and transitions breached complaints to `ESCALATED`, but the "notify the Commissioner" step is commented out with a TODO — resolving *which* commissioner owns a given municipality/ward is an Admin-module lookup that wasn't built (the spec's Admin scope was users/wards/categories/roles, not a commissioner-assignment table). Sending a notification to a guessed or wrong user would be worse than a visible gap; documented rather than papered over with dummy data.
- **Inline dispatch is the default in this reference implementation**; the Celery task exists as the documented production path for callers that shouldn't block on notification delivery (per Module 2's async-work rationale) — not wired as the default everywhere to keep the reference flows easier to read and test synchronously.
