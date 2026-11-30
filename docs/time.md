# Time Tracking

This document covers recording and managing time entries, including billing-rate
snapshots and visibility rules. It is separate from `README.md` by project
convention.

## Time entry fields

| Field | Required | Notes |
| --- | --- | --- |
| Date | Yes | Cannot be in the future. Defaults to today. |
| Matter | Yes | One matter per entry. |
| Timekeeper | Automatic | The signed-in user. Displayed read-only. |
| Working hours | Yes | 0.1 increments, greater than zero, maximum 24.0. |
| Billing hours | Yes | 0.1 increments, zero allowed, maximum 24.0. |
| Billing rate | No | USD/hour, prefilled from the timekeeper's default rate and overrideable per entry. |
| Narrative | Yes | Required description of the work performed; maximum 2,000 characters. |

Values such as `1.25` are rejected rather than rounded. Billing hours are not
required to be less than or equal to working hours.

The matter dropdown shows the full matter number, title, and client. Matters
without a client can still receive time, but new matters require a client.

## Permissions and visibility

- All signed-in users can create time entries for themselves.
- Regular users see and manage only their own entries.
- Administrators see and manage all entries.
- Administrators cannot create an entry on behalf of another timekeeper in this
  pass.
- Editing cannot change the timekeeper, but the date, matter, hours, billing
  rate, and narrative can be corrected.

Deletion uses a confirmation screen.

## Fast timer entries

The header fast timer creates a normal time entry when it is stopped. The entry
uses the timer start date and rounds elapsed time to the nearest `0.1` hour,
with a minimum of `0.1` and a maximum of `24.0`. Working and billing hours are
set to the same value. The narrative is prefilled with placeholder text so the
user can replace it on the edit screen before billing. See `docs/timer.md` for
the start, matter-association, and stop workflow.

## Getting Started checklist

The dashboard's **Track Billable Time** item completes after the current user
records their first time entry, whether through the fast timer or the manual
time-entry form. The audit log is the source of truth, so deleting that entry
later does not uncheck the item.

## Rate and timekeeper snapshots

At creation:

- `timekeeper_name` stores the user's full name and remains fixed.
- `billing_rate` is prefilled from the user's default rate but is editable per
  entry. The value stored on the entry is used for that entry regardless of
  later profile-rate changes.

If a user is deleted, their entries remain and retain the timekeeper-name
snapshot; the user foreign key is set to null.

## Routes

| Route | Access | Purpose |
| --- | --- | --- |
| `/time` | Signed in | List visible entries with page totals |
| `/time/new` | Signed in | Create an entry for the current user |
| `/time/<id>/edit` | Owner or administrator | Correct date, matter, hours, rate, or narrative |
| `/time/<id>/delete` | Owner or administrator | Confirmation and deletion |

## Dashboard

The **Time This Week** stat shows the current user's working-hour total for the
current Monday–Sunday week in the configured display timezone.

## Audit events

- `time_entry.created`
- `time_entry.updated`
- `time_entry.deleted`

## Schema

`time_entries` is an additive table with indexes on date, matter, and user. The
startup upgrade adds the `narrative` column to time-entry tables created before
that field existed. Legacy entries without a narrative remain readable and
require a narrative when edited.

## Tests

`tests/test_time.py` covers creation, editable billing-rate defaults and
overrides, timekeeper snapshots, narrative validation, date and 0.1-hour rules,
the 24-hour cap, billing-zero entries, member/admin visibility and permissions,
editing, deletion, page totals, dashboard rollups, audit events, table creation,
and the narrative-column upgrade.
