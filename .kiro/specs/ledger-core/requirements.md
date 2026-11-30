# Requirements Document

## Introduction

Revenant Ledger digitises the traditional paper shop ledger (khata) for small shopkeepers in Pakistan and South Asia. A shopkeeper photographs a handwritten ledger page; the system reads every line and turns it into a structured entry. The shopkeeper reviews and confirms entries before they affect any customer balance. Revenant Ledger then tracks per-customer credit (udhaar) and payment (jama) balances, supports WhatsApp reminders, and answers voice or text queries.

The **ledger-core** spec defines the foundational data layer and business logic: customer management, entry lifecycle (proposed → confirmed, or manual direct-to-confirmed), FIFO payment allocation, balance calculation with advance support, monthly summaries, a full audit trail, and a complete set of property-based tests that enforce the integer-money invariant and other correctness guarantees.

Scope for this spec: single-shopkeeper mode. Authentication and multi-tenancy are deferred to future specs.

---

## Glossary

- **Ledger_Engine**: The backend service (Python/FastAPI) that implements all ledger-core business logic.
- **Customer**: A person or entity that has a running credit/payment relationship with the shopkeeper.
- **Alias**: An alternate name or spelling used to refer to a Customer (e.g., a nickname or Roman-Urdu transliteration of an Urdu name).
- **Entry**: A single ledger line representing either an udhaar (credit given) or a jama (payment received).
- **Source**: The origin of an Entry — either `"manual"` (typed directly by the shopkeeper) or a photo reference string (e.g., `"page:<page_id>:row<n>"`).
- **Proposed_Entry**: An Entry in `"proposed"` status that has not yet been confirmed; excluded from all balance calculations.
- **Confirmed_Entry**: An Entry in `"confirmed"` status that is included in balance calculations.
- **Udhaar**: An Entry of type `"udhaar"` — credit given to a customer (money owed to the shopkeeper).
- **Jama**: An Entry of type `"jama"` — a payment received from a customer.
- **Unpaid_Udhaar**: A confirmed Udhaar entry that has not been fully covered by confirmed Jama payments allocated to it in FIFO date order.
- **FIFO_Allocation**: The process of applying Jama payments to a Customer's Udhaar entries in ascending date order (oldest first) until each Jama amount is exhausted.
- **Balance**: The net amount a Customer owes the shopkeeper, expressed in paisa. Computed as (sum of confirmed Udhaar amounts) − (sum of confirmed Jama amounts). A negative Balance means the customer has paid in advance.
- **Advance**: A state where a Customer's Balance is negative, meaning the customer has overpaid.
- **Days_Overdue**: The number of calendar days from the date of the oldest Unpaid_Udhaar entry to today. Zero when there are no Unpaid_Udhaar entries or when Balance ≤ 0.
- **Monthly_Summary**: Aggregated totals for a given calendar month: udhaar total for that month, jama total for that month, net change for the month, and total outstanding at month end.
- **Audit_Record**: An immutable, append-only log entry recording every create, confirm, unconfirm, edit, or delete action, including actor and timestamp.
- **Actor**: The agent responsible for an action — either `"shopkeeper"` (API-initiated) or `"system"` (internally triggered, e.g., cascade during a merge).
- **Confidence**: A per-field quality signal attached to photo-sourced entries — one of `"high"`, `"medium"`, or `"low"`.
- **Soft_Delete**: Marking a record as deleted without removing it from the database; deleted records are excluded from all queries unless explicitly requested.
- **Force_Flag**: An explicit boolean parameter in an API request that overrides a safety check (e.g., deleting a customer with a non-zero Balance).
- **amount_paisa**: The canonical money field — an integer count of paisa (1 rupee = 100 paisa). Floats are never used for money.
- **ISO_8601_Date**: A date string in `YYYY-MM-DD` format.

**Audit_Record action types added by page-review.** These are written by the page-review spec (see its requirements 1.22, 1.23, 3.19, 3.23, 3.24 and 4.9) and use the same Audit_Record fields as the ledger-core action types. Their Actor is `"shopkeeper"` or `"system"`, as set by page-review.

| Action type | Record type |
| --- | --- |
| `page.upload` | `page` |
| `page.create` | `page` |
| `page.read_failed` | `page` |
| `page_row.create` | `page_row` |
| `page_row.update` | `page_row` |
| `page_row.confirm` | `page_row` |
| `page_row.reject` | `page_row` |
| `page_row.restore` | `page_row` |
| `page_row.link_customer` | `page_row` |
| `import.create` | `import` |

**Audit_Record action types added by reminders-and-voice.** These are written by the reminders-and-voice spec (see its Requirement 7, criteria 4, 6 and 13) and use the same Audit_Record fields as the ledger-core action types. Their Actor is `"shopkeeper"`, or `"system"` when a Reminder is discarded because a Customer became Do_Not_Remind.

| Action type | Record type |
| --- | --- |
| `reminder_settings.update` | `reminder_settings` |
| `reminder.draft` | `reminder` |
| `reminder.edit` | `reminder` |
| `reminder.approve` | `reminder` |
| `reminder.discard` | `reminder` |

---

## Requirements

### Requirement 1: Customer Management

**User Story:** As a shopkeeper, I want to create, view, update, and remove customer records, so that I can maintain an accurate list of people who owe me money or have a credit with me.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL allow creation of a Customer record with at minimum a name field; the name MAY be in Urdu script, Roman Urdu, or English.
2. THE Ledger_Engine SHALL return a unique identifier for every created Customer.
3. WHEN a request is received to retrieve a Customer by identifier, THE Ledger_Engine SHALL return the Customer record including name, creation timestamp, and current soft-delete status.
4. WHEN a request is received to update a Customer's name, THE Ledger_Engine SHALL persist the new name and create an Audit_Record capturing the previous and new values.
5. WHEN a delete request is received for a Customer whose current Balance is zero, THE Ledger_Engine SHALL soft-delete the Customer and create an Audit_Record with actor "shopkeeper".
6. IF a delete request is received for a Customer whose current Balance is not zero and the request does not include an explicit Force_Flag set to true, THEN THE Ledger_Engine SHALL return HTTP 409 with an error message that includes the current Balance in paisa.
7. IF a delete request is received for a Customer whose current Balance is not zero and the Force_Flag is set to true, THEN THE Ledger_Engine SHALL soft-delete the Customer and create an Audit_Record with actor "shopkeeper".
8. WHEN a request is received to list all Customers, THE Ledger_Engine SHALL exclude soft-deleted Customers from the default response.
9. IF a request is received for a Customer identifier that does not exist, THEN THE Ledger_Engine SHALL return HTTP 404.

---

### Requirement 2: Customer Alias Management

**User Story:** As a shopkeeper, I want to record multiple names for the same customer and merge duplicate customer records, so that entries recorded under different spellings are always linked to the correct person.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL allow one or more Aliases to be associated with a Customer.
2. WHEN an Alias is added to a Customer, THE Ledger_Engine SHALL store the Alias and create an Audit_Record.
3. WHEN a merge request is received specifying a source Customer and a target Customer, THE Ledger_Engine SHALL reassign all Entries and Aliases from the source Customer to the target Customer, soft-delete the source Customer, and create Audit_Records for each reassignment with actor "system".
4. IF a merge is requested where source and target Customer identifiers are identical, THEN THE Ledger_Engine SHALL return HTTP 400.
5. WHEN a search is performed by name or alias, THE Ledger_Engine SHALL match against both the primary name and all associated Aliases.

---

### Requirement 3: Entry Creation and Proposal

**User Story:** As a shopkeeper, I want each photographed ledger line to become a structured entry with a confidence indicator, and I want to be able to create manual entries directly, so that I can review uncertain values before they affect my balances.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL accept Entry creation requests containing: Customer identifier, amount_paisa (integer), entry type (udhaar or jama), ISO_8601_Date, Source string, and optional notes.
2. WHEN an Entry creation request is received where Source is not `"manual"`, THE Ledger_Engine SHALL create the Entry in `"proposed"` status regardless of any status field supplied by the caller.
3. WHEN an Entry creation request is received where Source is `"manual"` and no initial status is specified, THE Ledger_Engine SHALL create the Entry in `"proposed"` status.
4. WHEN an Entry creation request is received where Source is `"manual"` and the caller sets the initial status to `"confirmed"`, THE Ledger_Engine SHALL create the Entry in `"confirmed"` status and create an Audit_Record capturing the creation-as-confirmed event with actor "shopkeeper".
5. WHEN a photo-sourced Entry is created, THE Ledger_Engine SHALL store a Confidence value (`"high"`, `"medium"`, or `"low"`) for each of the following fields: amount_paisa, entry type, and date.
6. IF an Entry creation request contains an amount_paisa value that is not a positive integer, THEN THE Ledger_Engine SHALL return HTTP 422.
7. IF an Entry creation request references a Customer identifier that does not exist or is soft-deleted, THEN THE Ledger_Engine SHALL return HTTP 404.
8. THE Ledger_Engine SHALL return the created Entry including its assigned identifier and status.

---

### Requirement 4: Entry Confirmation

**User Story:** As a shopkeeper, I want to confirm proposed entries one at a time after reviewing them, so that only entries I have checked affect my customer balances.

#### Acceptance Criteria

1. WHEN a shopkeeper confirms a Proposed_Entry, THE Ledger_Engine SHALL transition the Entry status to `"confirmed"` and create an Audit_Record with actor "shopkeeper".
2. WHILE an Entry is in `"proposed"` status, THE Ledger_Engine SHALL exclude it from all Balance calculations and all Monthly_Summary totals.
3. WHEN a Proposed_Entry is confirmed, THE Ledger_Engine SHALL make the Entry immediately available for Balance calculation and FIFO_Allocation.
4. IF a confirmation request is received for an Entry that is already in `"confirmed"` status, THEN THE Ledger_Engine SHALL return HTTP 409.
5. IF a confirmation request is received for an Entry identifier that does not exist, THEN THE Ledger_Engine SHALL return HTTP 404.
6. WHERE Source is `"manual"` and the Entry was created directly in `"confirmed"` status, THE Ledger_Engine SHALL treat that Entry as already confirmed; a subsequent confirmation request for the same Entry SHALL return HTTP 409 per criterion 4.

---

### Requirement 5: Duplicate Prevention

**User Story:** As a shopkeeper, I want the system to prevent me from accidentally confirming the same photographed line twice, so that my balances are never inflated by duplicates.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL enforce a uniqueness constraint on the combination of: Customer identifier, amount_paisa, entry type, ISO_8601_Date, and Source string for Confirmed_Entries.
2. IF a confirmation request would produce a Confirmed_Entry that duplicates an existing Confirmed_Entry on all five fields listed in criterion 1, THEN THE Ledger_Engine SHALL return HTTP 409 with a message identifying the conflicting entry identifier.
3. THE Ledger_Engine SHALL apply the duplicate check only among Confirmed_Entries; multiple Proposed_Entries with the same field values MAY coexist.

---

### Requirement 6: Entry Editing and Deletion

**User Story:** As a shopkeeper, I want to correct mistakes in an entry and remove entries that were added in error, so that my ledger always reflects what actually happened.

#### Acceptance Criteria

1. WHEN a shopkeeper submits an edit request for an Entry, THE Ledger_Engine SHALL update the specified fields and create an Audit_Record capturing the previous values, new values, actor "shopkeeper", and timestamp.
2. THE Ledger_Engine SHALL permit editing of amount_paisa, entry type, ISO_8601_Date, and notes fields.
3. IF an edit would change amount_paisa to a value that is not a positive integer, THEN THE Ledger_Engine SHALL return HTTP 422.
4. WHEN a shopkeeper submits a delete request for an Entry, THE Ledger_Engine SHALL soft-delete the Entry and create an Audit_Record with actor "shopkeeper".
5. WHEN an Entry is soft-deleted, THE Ledger_Engine SHALL immediately exclude it from all Balance calculations.
6. IF an edit or delete request references an Entry identifier that does not exist, THEN THE Ledger_Engine SHALL return HTTP 404.

---

### Requirement 7: Balance Calculation

**User Story:** As a shopkeeper, I want to see each customer's current balance and how overdue their oldest unpaid credit is, so that I know who to follow up with first.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL compute Balance for a Customer as the integer result of (sum of all confirmed Udhaar amount_paisa values) − (sum of all confirmed Jama amount_paisa values), using only integer arithmetic.
2. THE Ledger_Engine SHALL NOT store Balance as a persistent field; it SHALL be derived from Entry records on each retrieval.
3. THE Ledger_Engine SHALL apply FIFO_Allocation when computing which Udhaar entries are Unpaid_Udhaar: Jama payments are applied to the Customer's confirmed Udhaar entries in ascending date order until each Jama amount is exhausted.
4. THE Ledger_Engine SHALL compute Days_Overdue as the number of calendar days from the date of the oldest Unpaid_Udhaar entry to today's date.
5. WHEN no Unpaid_Udhaar entries exist for a Customer, THE Ledger_Engine SHALL return Days_Overdue as 0.
6. WHEN a Customer's Balance is negative (Advance state), THE Ledger_Engine SHALL return Days_Overdue as 0 and label the Balance as an advance in the response.
7. WHEN the balance list is returned, THE Ledger_Engine SHALL sort Customers by Days_Overdue in descending order, placing customers with Days_Overdue = 0 (including Advance customers) at the end.
8. THE Ledger_Engine SHALL include Hypothesis property test PBT-7a: for any sequence of confirmed Udhaar and Jama entries for a Customer, the total of FIFO-allocated Jama payments never exceeds the total confirmed Udhaar amount for that Customer.
9. THE Ledger_Engine SHALL include Hypothesis property test PBT-7b: the FIFO_Allocation result for a Customer is identical regardless of the insertion order of Jama entries into the database.
10. THE Ledger_Engine SHALL include Hypothesis property test PBT-7c: if the sum of confirmed Jama amounts exceeds the sum of confirmed Udhaar amounts for a Customer, then Balance is negative and Days_Overdue is 0.

---

### Requirement 8: Monthly Summary

**User Story:** As a shopkeeper, I want a monthly summary of credits given and payments received, so that I can understand my cash flow and how much is owed at the end of each month.

#### Acceptance Criteria

1. WHEN a monthly summary request is received for a given calendar month, THE Ledger_Engine SHALL return the following four values computed from Confirmed_Entries only:
   - **udhaar_total_paisa**: sum of amount_paisa for all confirmed Udhaar entries dated within that calendar month.
   - **jama_total_paisa**: sum of amount_paisa for all confirmed Jama entries dated within that calendar month.
   - **net_change_paisa**: udhaar_total_paisa minus jama_total_paisa for that calendar month.
   - **total_outstanding_paisa**: sum of all confirmed Entry amounts (all time, up to and including the last day of that calendar month), computed as (sum of all confirmed Udhaar amount_paisa on or before month end) − (sum of all confirmed Jama amount_paisa on or before month end).
2. THE Ledger_Engine SHALL use integer arithmetic for all four summary values.
3. WHEN a monthly summary is requested for a month in which there are no Confirmed_Entries, THE Ledger_Engine SHALL return all four values as 0.
4. IF a monthly summary request specifies an invalid month format (not YYYY-MM), THEN THE Ledger_Engine SHALL return HTTP 422.
5. WHEN a monthly summary is requested without specifying a Customer, THE Ledger_Engine SHALL aggregate across all Customers for the shopkeeper's ledger.
6. WHEN a monthly summary is requested for a specific Customer identifier, THE Ledger_Engine SHALL compute all four values using only that Customer's Entries.

---

### Requirement 9: Audit Trail

**User Story:** As a shopkeeper, I want every change to my ledger recorded permanently, so that I can always trace back what happened and who did it.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL create an Audit_Record for every create, confirm, unconfirm, edit, soft-delete, and merge action.
2. WHEN an Audit_Record is created, THE Ledger_Engine SHALL capture: action type, affected record identifier, actor (`"shopkeeper"` or `"system"`), ISO_8601 timestamp (UTC), and a snapshot of all field values before and after the action.
3. THE Ledger_Engine SHALL NOT permit modification or deletion of any Audit_Record once written.
4. WHEN a merge operation is performed, THE Ledger_Engine SHALL create Audit_Records for every reassigned Entry and Alias with actor "system".
5. WHEN an Entry is created as confirmed (manual direct-to-confirmed), THE Ledger_Engine SHALL create an Audit_Record capturing the creation-as-confirmed event with actor "shopkeeper".
6. WHEN an Audit_Record is requested by record identifier, THE Ledger_Engine SHALL return the full Audit_Record including all captured fields.

---

### Requirement 10: API Error Responses

**User Story:** As a developer integrating with ledger-core, I want consistent, descriptive error responses, so that I can handle failures gracefully in the client application.

#### Acceptance Criteria

1. WHEN THE Ledger_Engine receives a request with a missing or malformed required field, THE Ledger_Engine SHALL return HTTP 422 with a JSON body containing a machine-readable `error_code` and a human-readable `message` in English.
2. WHEN THE Ledger_Engine receives a request referencing an identifier that does not exist, THE Ledger_Engine SHALL return HTTP 404 with a JSON body containing `error_code` and `message`.
3. WHEN THE Ledger_Engine receives a request that would violate a business rule (duplicate confirmation, non-zero balance delete without Force_Flag, unconfirm of a manual entry), THE Ledger_Engine SHALL return HTTP 409 with a JSON body containing `error_code` and `message`.
4. WHEN THE Ledger_Engine receives a request with a structurally valid payload but a semantically invalid value (e.g., amount_paisa is zero or negative), THE Ledger_Engine SHALL return HTTP 422 with a JSON body containing `error_code` and `message`.
5. THE Ledger_Engine SHALL use consistent `error_code` strings across all endpoints (e.g., `"CUSTOMER_NOT_FOUND"`, `"DUPLICATE_ENTRY"`, `"NON_ZERO_BALANCE"`).
6. THE Ledger_Engine SHALL NOT include internal stack traces or database error details in error responses returned to the caller.

---

### Requirement 11: Integer Money Invariant

**User Story:** As a developer, I want money to be stored and processed exclusively as integer paisa throughout the system, so that floating-point rounding errors can never corrupt a customer's balance.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL store all monetary values exclusively as `amount_paisa: int` in the database schema and in all Pydantic models.
2. THE Ledger_Engine SHALL NOT accept, store, or return any monetary value as a float or decimal type at any API boundary.
3. WHEN monetary values are displayed to a user, THE Ledger_Engine SHALL convert paisa to rupees only at the presentation layer, not in any stored or computed field.
4. THE Ledger_Engine SHALL include Hypothesis property test PBT-11a: for any arbitrary sequence of integer amount_paisa values, serialising an Entry to JSON and deserialising it returns an identical integer amount_paisa value (round-trip exact).
5. IF a request payload contains a monetary value that is not a JSON integer (e.g., a float such as `100.5`), THEN THE Ledger_Engine SHALL return HTTP 422.

---

### Requirement 12: Property-Based Test Coverage

**User Story:** As a developer, I want a suite of Hypothesis property tests covering the core invariants, so that correctness is enforced across a wide range of generated inputs rather than only hand-picked examples.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL include Hypothesis property test PBT-12a (linked to Requirement 1): for any Customer created with a valid name, retrieving the Customer by its returned identifier yields the same name.
2. THE Ledger_Engine SHALL include Hypothesis property test PBT-12b (linked to Requirement 5): no sequence of API calls can produce two Confirmed_Entries with identical (Customer, amount_paisa, type, date, Source) tuples.
3. THE Ledger_Engine SHALL include Hypothesis property test PBT-12c (linked to Requirement 7): for any set of confirmed Entries for a Customer, Balance equals (sum of Udhaar amount_paisa) − (sum of Jama amount_paisa), computed using integer arithmetic.
4. THE Ledger_Engine SHALL include Hypothesis property test PBT-12d (linked to Requirement 8): for any calendar month, net_change_paisa equals udhaar_total_paisa minus jama_total_paisa for that month.
5. THE Ledger_Engine SHALL include Hypothesis property test PBT-12e (linked to Requirement 9): for any action that produces an Audit_Record, the before-snapshot and after-snapshot fields in the Audit_Record together account for every field that was changed.
6. THE Ledger_Engine SHALL include Hypothesis property test PBT-12f (linked to Requirement 6): soft-deleting an Entry and then computing Balance yields the same result as if that Entry had never been confirmed.
7. THE Ledger_Engine SHALL include Hypothesis property test PBT-12g (linked to Requirement 13): for any photo-sourced Confirmed_Entry, performing confirm-then-unconfirm restores every affected Customer's Balance to its value before the confirmation step.

---

### Requirement 13: Entry Unconfirmation

**User Story:** As a shopkeeper, I want to move a confirmed photo-sourced entry back to proposed status after spotting a misread Urdu digit, so that I can correct it without permanently corrupting my balances.

#### Acceptance Criteria

1. WHEN a shopkeeper requests to unconfirm a Confirmed_Entry whose Source is not `"manual"`, THE Ledger_Engine SHALL transition the Entry status back to `"proposed"`, immediately exclude it from all Balance calculations, and create an Audit_Record capturing actor "shopkeeper" and the timestamp.
2. IF a shopkeeper requests to unconfirm a Confirmed_Entry whose Source is `"manual"`, THEN THE Ledger_Engine SHALL return HTTP 409 because manual entries are directly trusted and may not be unconfirmed.
3. IF an unconfirm request is received for an Entry that is already in `"proposed"` status, THEN THE Ledger_Engine SHALL return HTTP 409.
4. WHEN an Entry is unconfirmed, THE Ledger_Engine SHALL recalculate the affected Customer's Balance on next retrieval, excluding the unconfirmed Entry.
5. IF an unconfirm request references an Entry identifier that does not exist, THEN THE Ledger_Engine SHALL return HTTP 404.

---

### Requirement 14: Single-User Scope

**User Story:** As a developer building ledger-core, I want the spec to define the single-shopkeeper scope clearly, so that authentication complexity is deferred and the audit trail uses well-defined actor values.

#### Acceptance Criteria

1. THE Ledger_Engine SHALL operate in single-shopkeeper mode for this spec: every ledger belongs to exactly one shopkeeper, and no multi-tenant data isolation is implemented.
2. THE Ledger_Engine SHALL record actor values in Audit_Records as either `"shopkeeper"` (for actions initiated by the shopkeeper via the API) or `"system"` (for internally triggered records such as cascade audit entries during a merge operation).
3. THE Ledger_Engine SHALL NOT implement authentication or authorization in this spec; all API endpoints are unsecured. Authentication is noted as future work.
4. THE Ledger_Engine SHALL use the actor label `"shopkeeper"` in all Audit_Records, documentation, and error messages rather than any user identifier or session token.
