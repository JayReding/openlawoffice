# Matters

This document covers the first matters slice: matter types, matters, and the
jurisdiction list. It is separate from `README.md` by project convention.

## Scope

Included:

- Matter types with 33 seeded defaults and admin-managed custom types.
- Matter list, creation, detail, and editing pages.
- Client selection and six-digit client-scoped matter numbering.
- U.S. state, D.C., and territory jurisdiction selection.
- Optional matter description.
- Originating and responsible attorney assignments to app users.
- Matter contact links with per-matter classifications.
- Dashboard matter count and first-matter checklist state.
- Audit events for matter, attorney, and contact-link changes.

Not included yet:

- Matter statuses.
- Billing rates, time entries, and billing links.
- Federal or non-U.S. jurisdictions. Jurisdiction is intentionally limited to
  states, D.C., and territories for now.

## Data model

### `matter_types`

- `name` — display name, up to 100 characters.
- `normalized_name` — whitespace-collapsed and casefolded, unique.
- `is_default` — identifies seeded built-in types.
- `active` — inactive types are hidden from new matter forms.
- `created_by_id` — nullable for seeded defaults.
- timestamps.

### `matters`

- `title` — required, up to 200 characters.
- `client_id` — required for new matters; nullable only for legacy records.
- `matter_number` — six-digit per-client sequence, nullable only for legacy
  records.
- `matter_type_id` — required foreign key.
- `jurisdiction` — required two-letter state/territory code.
- `description` — optional, up to 10,000 characters.
- `originating_attorney_id` — optional user assignment.
- `responsible_attorney_id` — optional user assignment.
- `created_by_id` — nullable if the creating account is later removed.
- timestamps.

A unique constraint on `(client_id, matter_number)` prevents duplicate numbers
within a client. The display number is `ClientID.MatterID`, for example
`000001.000001`.

### `matter_contacts`

- `matter_id` and `contact_id` — foreign keys.
- `classification` — Client Contact, Co-Counsel, Opposing Counsel,
  Opposing Local Counsel, or Other Contact.
- `created_by_id` and `created_at`.
- A unique constraint prevents the same contact from being linked twice with
  the same classification. The same contact may have multiple classifications
  on one matter.

Deleting a contact cascades its matter links. Deleting a user clears originating
and responsible attorney assignments while retaining the matter.

## Default matter types

The defaults are defined in `openlawoffice/matter_seed.py` and seeded
idempotently during app startup:

Appellate, Bankruptcy, Business Formation, Business Litigation, Civil,
Corporate, Consumer Protection, Criminal, Debtor/Creditor, Education, Elder Law,
Employment, ERISA, Estate Planning, Family Law, General Litigation, General
Practice, Government and Elections, Guardianship, Immigration, Insurance,
Intellectual Property, Long-Term Care, Military, Minerals, Oil, and Gas,
Personal Injury, Probate, Real Estate, Real Estate Litigation, Social Security,
Tax, Unemployment, Workers Compensation.

Seeding inserts only missing normalized names. A unique index plus a retry after
integrity errors prevents duplicates across restarts and concurrent workers.

## Permissions

- All signed-in users can view the matter list and matter details.
- Only administrators can create or edit matters.
- Only administrators can link or unlink contacts.
- Only administrators can manage matter types at `/settings/matter-types`.
- Matter type creation uses the same admin guard as firm settings.

## Matter type management

Administrators can:

- Add custom types.
- Deactivate and reactivate any type, including built-in types.
- See how many matters use each type.

Rules:

- Duplicate names are rejected case-insensitively after whitespace normalization.
- A duplicate of an inactive type must be reactivated rather than recreated.
- At least one type must remain active.
- Types are never deleted, so existing matters always retain a valid type.
- Inactive types remain visible on existing matters and are labeled as inactive.

## Matter form

`GET/POST /matters/new` and `GET/POST /matters/<id>/edit`

- Matter title — required.
- Client — required dropdown of clients, showing `ClientID — name`.
- Matter type — required dropdown of active types.
- Jurisdiction — required dropdown of the 50 states, D.C., and territories.
- Originating attorney — optional assignment to an active app user.
- Responsible attorney — optional assignment to an active app user.
- Description — optional multiline field, maximum 10,000 characters.

The client and matter number are immutable after creation. The edit screen
shows the assigned client and number read-only. Legacy matters without a client
can be assigned once through the edit screen, which generates the next matter
number for the selected client.

The description is displayed on the detail page with line breaks preserved and
normal HTML escaping. Attorney selectors show each user's professional role.

## Matter contacts

Matter details display linked contacts and their classifications. Administrators
can link or remove contacts from either side:

- On the matter page, choose an existing contact and classification.
- On the contact page, choose a matter and classification.

Both sides show the resulting linked records and support removal.

## Routes

| Route | Access | Purpose |
| --- | --- | --- |
| `/matters` | Signed in | Matter list |
| `/matters/new` | Administrator | Create a matter |
| `/matters/<id>` | Signed in | Matter detail |
| `/matters/<id>/edit` | Administrator | Edit matter details and attorneys |
| `/matters/<id>/contacts` | Administrator | Link a contact |
| `/matters/<id>/contacts/<link_id>/delete` | Administrator | Unlink a contact |
| `/settings/matter-types` | Administrator | List and add matter types |
| `/settings/matter-types/<id>/toggle` | Administrator | Deactivate/reactivate |

## Dashboard integration

- The Matters stat card shows the current matter count and links to the list.
- For administrators, the “Create Your First Client” checklist item completes
  once a client exists, before the “Add Your First Matter” item.
- The first-matter checklist item is marked complete when at least one matter
  exists. Non-admin users do not see these creation checklist items because
  they cannot create clients or matters.

## Audit events

- `matter.created`
- `matter.updated`
- `matter.contact_linked`
- `matter.contact_unlinked`
- `matter_type.created`
- `matter_type.deactivated`
- `matter_type.reactivated`

Audit details include identifiers, classifications, and changed field names,
not matter descriptions.

## Schema and tests

New tables are created by the existing additive startup schema bootstrap, and
default types are seeded immediately afterward. The startup upgrade adds
`originating_attorney_id`, `responsible_attorney_id`, `client_id`, and
`matter_number` columns to existing matter tables, plus a unique
client/matter-number index. The `clients` and `matter_contacts` tables are
additive.

`tests/test_matters.py` covers:

- Exact default seeding and idempotence.
- Admin-only type management.
- Custom type creation and duplicate normalization.
- Inactive type behavior and last-active-type protection.
- Matter creation, optional descriptions, validation, list, and detail.
- Member access to matter viewing but not creation or type management.
- Client requirement, per-client numbering, numbering display, client
  immutability, and legacy assignment.
- Audit events and dashboard checklist updates.

`tests/test_matter_contacts.py` covers attorney assignments, matter editing,
contact linking from both sides, classifications, cascades, permissions, and the
legacy matter schema upgrade.
