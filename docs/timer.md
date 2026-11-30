# Fast Timer

This document covers the header fast timer, its popup, and how a running timer
becomes a time entry. It is separate from `README.md` by project convention.

## Purpose

The fast timer records elapsed work without requiring the full time-entry form
up front. A user starts the timer from the header, optionally assigns a matter
while the timer runs, and stops it when the work is complete. Stopping creates a
normal time entry on the user's timesheet with placeholder narrative text that
the user replaces before billing.

## Data model

### `active_timers`

- `user_id` — owner of the timer; unique, so each user has at most one active
  timer.
- `matter_id` — optional matter assigned while the timer is running. Deleting
  the matter clears this association.
- `started_at` — UTC timestamp captured when the user pressed **Start Timer**.
- timestamps.

The timer is stored on the server, not in the browser. It survives page
navigation, sign-out, and application restarts. Deleting a user cascades to
their active timer. The `active_timers` table is created additively at startup,
so existing installations gain it without losing data.

## Header control

The authenticated header shows one timer control next to the user's name.

- **Idle:** **Start Timer** submits a CSRF-protected form. The server records
  the start time and reloads the current page with the timer popup open.
- **Running:** the control shows a live `HH:MM:SS` elapsed time. Selecting it
  opens the timer popup without navigating away.

Starting a timer while one is already running reopens the existing timer rather
than creating a second one. A database uniqueness constraint protects this rule
under concurrent submissions.

## Timer popup

The popup shows:

- Live elapsed time and the localized start time.
- A matter dropdown listing every matter by number, title, and client.
- **Save Matter** to associate or change the matter while the timer runs.
- **Stop & Save** to end the timer and create the time entry.
- **Close** to dismiss the popup while leaving the timer running.

If no matter is selected, stopping is rejected with a clear message. If no
matters exist, the popup explains that a matter is required and disables
stopping.

## Stopping a timer

When a timer is stopped with a matter assigned, the application:

1. Creates a time entry for the signed-in user.
2. Uses the timer start date in the configured display timezone, including
   timers that cross midnight.
3. Rounds elapsed time to the nearest `0.1` hour.
4. Applies a minimum of `0.1` hour and a maximum of `24.0` hours.
5. Sets working hours and billing hours to the same value.
6. Snapshots the user's full name as the timekeeper.
7. Copies the user's default billing rate as the entry rate, which remains
   editable.
8. Uses the placeholder narrative
   `Timer entry — replace this narrative.`
9. Deletes the active timer.
10. Redirects to the new entry's edit screen so the narrative can be replaced
    immediately.

The normal time-entry rules still apply: the narrative is required, the billing
rate is editable, dates cannot be in the future, hours use `0.1` increments, and
entries cannot exceed `24.0` hours.

## Dashboard checklist

A user's first time entry, whether created by stopping the timer or through the
manual time-entry form, completes the dashboard's **Track Billable Time** item.
The audit log is the source of truth, so deleting the entry later leaves the
item complete.

## Routes

| Route | Access | Purpose |
| --- | --- | --- |
| `/timer/start` | Signed in | Start a timer, or reopen the existing one |
| `/timer/matter` | Signed in | Assign, change, or clear the timer's matter |
| `/timer/stop` | Signed in | Create the time entry and delete the timer |

All timer routes use same-origin, CSRF-protected form submissions. Redirect
targets are validated to prevent open redirects.

## Audit events

- `timer.started`
- `timer.stopped` — includes the resulting time-entry ID and elapsed hours.
- `time_entry.created` — includes `"source": "timer"` for timer-created entries.

## Client behavior

`static/js/timer.js` updates every elapsed-time display once per second and
manages the native dialog. The server-rendered elapsed time is used before the
script runs, so the clock remains useful without JavaScript. Closing the popup
with the close control or Escape leaves the timer running.

## Tests

`tests/test_timer.py` covers login protection, start and repeat-start behavior,
matter association, blocking a stop without a matter, placeholder narrative,
rate snapshots, duration rounding, the minimum and maximum, cross-midnight
dates, per-user isolation, the no-matters state, audit events, and static asset
delivery.
