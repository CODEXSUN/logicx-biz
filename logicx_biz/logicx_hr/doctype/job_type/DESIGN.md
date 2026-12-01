# Job Type

What a job record belongs to. Job Attachment, Job Comments, Job Estimate, Job Execution and Job
Location each name their job through two fields: **Job Type**, which says what kind of record the
job is (an Enquiry, a Task, a Customer, ...), and **Job ID**, the record itself.

| DocType | Module | Purpose |
|---------|--------|---------|
| **Job Type** | LogicX HR | One row = one kind of job, named after the DocType it stands for. |
| **Job Attachment**, **Job Comments**, **Job Estimate**, **Job Execution**, **Job Location** | LogicX HR | Name their job through `job_type` and `job_id`. |
| **Job Activity** | LogicX HR | The job's timeline, against the same `job_type` / `job_id`. The five doctypes above post to it (see [../job_activity_type/DESIGN.md](../job_activity_type/DESIGN.md)). |
| **Job Summary** | LogicX HR | One row per `job_type` + `job_id`: the job's counts of Job Comments, Job Activity and Job Executions Completed and Running, kept by those three (see [../job_summary/Design.md](../job_summary/Design.md)). |

## How it works

```
Job Execution JOBEXE7
   job_type = "Duty Reporting"  ------> Job Type "Duty Reporting"  (a master row, named after DocType "Duty Reporting")
   job_id   = "DT7"             ------> Duty Reporting "DT7"       (Dynamic Link: its DocType is the value of job_type)

Job Execution JOBEXE8
   job_type = "Enquiry"         ------> Job Type "Enquiry"
   job_id   = "ENQ109"          ------> Enquiry "ENQ109"
```

`job_id` is a Frappe **Dynamic Link** whose `options` is `job_type`: Frappe reads the value of
`job_type` as the DocType of `job_id`. A Job Type's name must therefore be an exact DocType name,
which is why it is named after its `document_type` field, a Link to DocType. A Job Type whose name is
not a DocType would make every `job_id` against it fail Frappe's link check.

On save, Frappe checks that `job_id` exists in the DocType named by `job_type`. When `job_type` is
empty and `job_id` is set, it fails with "Job Type must be set first".

## Job Type

Naming: `field:document_type`, so the name is the DocType's name, e.g. `Enquiry`, `Duty Reporting`.
Rename is off: a renamed Job Type would no longer match its DocType.

| Field | Label | Type | Notes |
|-------|-------|------|-------|
| `document_type` | Document Type | Link -> DocType, reqd, unique | The DocType that a Job ID of this type points at. |

Sort: `idx` descending, like Enquiry Status. The link-field dropdown and the list view follow it, so
the seeded types keep the order below. Job Types added through the UI get idx 0 and sort last.

Permissions:

- **TM User:** read, select, report, export, email and print. TM Users pick Job Types but don't
  create or change them.
- **TM Admin:** full rights, plus permlevel 1.

### Default Job Types

Seeded by the `create_job_types` patch, in this order:

| Job Type | DocType from | Job ID looks like |
|----------|--------------|-------------------|
| Enquiry | LogicX HR | `ENQ109` |
| Duty Reporting | LogicX HR | `DT7` (`REPORTING222` before 0.1.112) |
| Job Task | LogicX HR | `T12` |
| Customer | ERPNext (Selling) | the customer's name / ID |
| Supplier | ERPNext (Buying) | `S1227` |

A Job Task (`doctype/job_task`) is logicx_biz's own task, with an Enquiry's fields: Mobile (optional
here), Customer, Title, List in (Enquiry Group), Assigned To, Task Details, the hidden Due Date and
Priority, Lead By, Date and Status (Enquiry Status). Like an Enquiry, it fills in Lead By with the
user's Employee on save, and goes to Open when a Job Activity is added to it on New or Re-open.
logicx-front calls it a Task; `task_view.py` serves its pages. It may also be put under a job, as
its Sub Task, through its own optional Job Type and Job ID (see [The job fields](#the-job-fields)).

Duty used to be SOP Item (now SOP). The `rename_sop_doctypes` patch replaced the "SOP Item" Job Type
with "Duty". Job rows already against SOP Item stay on an "SOP" Job Type, which is out of the picker;
on a site with no such rows, the type was deleted.

Duty Reporting then took Duty's place, at the same idx. The
`replace_duty_job_type_with_duty_reporting` patch keeps the "Duty" Job Type, out of the picker, for
rows already against a Duty, and deletes it on a site with none.

Job Task took the place of Task (ERPNext's Projects Task) the same way, at the same idx: the
`replace_task_job_type_with_job_task` patch keeps the "Task" Job Type, out of the picker, for rows
already against a Task, and deletes it on a site with none.

A type whose DocType is missing on the site is skipped with a printed note rather than failing the
migrate.

## The job fields

The same three fields on all five doctypes:

| Field | Label | Type | Notes |
|-------|-------|------|-------|
| `job_type` | Job Type | Link -> Job Type, reqd | `link_filters` limits the picker to the five default types. `remember_last_selected_value`: a new form starts with the type picked last. In list view and standard filters. |
| `job_id` | Job ID | Dynamic Link (`options: job_type`), reqd | In list view and standard filters. |
| `enquiry` | Enquiry | Link -> Enquiry, read-only | **Legacy.** Optional, not in the list view or standard filters, and not read by any code. Only rows that predate `job_type` / `job_id` have it; on every other row it is empty, and so hidden. |

`job_type` and `job_id` come first on four of the doctypes, and after `date` on Job Execution.
Job Activity has the same `job_type` / `job_id` pair, without `enquiry`.

**Job Comments** is the exception: a comment can be on a mobile number alone, with no job, so
neither `job_type` nor `job_id` is reqd there. Its `mobile` (Link -> Mobile Contact) says which:

| The comment has | Then | `mobile` |
|-----------------|------|----------|
| `job_type` = `Enquiry` or `Job Task`, and `job_id` | on that Enquiry or Job Task | Its Mobile, fetched on save; empty for a Job Task without one. Read-only. |
| another `job_type` and `job_id` | on that job | Empty. Read-only. |
| neither | on the number | Entered by hand, and required. |

`JobComments.validate_job_or_mobile` enforces this on save: Job Type and Job ID are set together or
not at all, and with neither, Mobile is required. A Job Type without a Job ID, or no job and no
Mobile, is refused. The form marks the fields required and read-only to match (`set_job_or_mobile`
in `job_comments.js`). That is done in the form script rather than with `mandatory_depends_on`,
whose expression would need JS's `!`. A comment on a number alone posts no Job Activity, as it has
no job to post to.

**Job Task** has `job_type` and `job_id` too, after Status, with the same `link_filters`, but
neither is reqd and there is no `enquiry` field: a Job Task may stand alone, or be put under any job
as its **Sub Task**, another Job Task included. `JobTask.validate_job` takes both or neither, and
refuses a Job Task under itself. Put under a job, it posts "Sub Task {name}: {title}" to that job's
Job Activity (see [../job_activity_type/DESIGN.md](../job_activity_type/DESIGN.md#job-task)).

**Title:** `title_field` is `job_id` on Job Attachment, Job Comments, Job Execution, Job Location and
Job Activity, so a link to one of them shows its Job ID. Job Estimate's is `item_name`.

### Job Activity

Each of the five doctypes, and a Job Task put under a job, posts a **Job Activity** row against its
own `job_type` / `job_id` when it is saved. Job Comments posts the comment itself, so Job Activity holds the job's full timeline.
Nothing is posted while `job_id` is empty. Which changes post a row, what it says, and how it names
the record that posted it are in [../job_activity_type/DESIGN.md](../job_activity_type/DESIGN.md).

### WhatsApp button (Job Comments)

The button sends to the comment's own `mobile`: the Enquiry's or Job Task's when Job Type is
`Enquiry` or `Job Task`, or the number the comment was made on when it has no job. For any other
type, or a Job Task with no Mobile, it opens WhatsApp with the comment and no number, and the user
picks the contact.

## Activity menu

The Enquiry, Duty Reporting, Job Task, Customer and Supplier forms have an **Activity** button.
Task's and Duty's forms do not. Its menu has Job Activity, Job Comments, Job Estimate, Job Execution, Job
Location, Job Attachment and Job Task (the record's Sub Tasks), in that order, and each one opens
that doctype's list on the record:
on Enquiry `ENQ109`, Activity > Job Execution opens the Job Execution list filtered on Job Type
`Enquiry` and Job ID `ENQ109`. The Job Type is the form's DocType, as a Job Type is named after its
DocType. The two filters are the list's standard ones, so they can be changed or cleared there. Job
Comments made on a mobile number alone have no job, so they aren't in the list.

The button is on saved records only. It lists only the doctypes the user can read, and isn't shown
when they can read none: the job doctypes grant only TM User and TM Admin, and a Customer or
Supplier may be opened by a user with neither role.

`public/js/job_activity_menu.js` adds it, through one `refresh` handler on all five forms. It is
loaded at desk boot from `app_include_js` rather than from the forms' own scripts, because Customer
and Supplier are ERPNext's. The forms and the menu items are the two lists at the top of the file.

## API

Clients send and filter by `job_type` + `job_id` (see the `Frappe.Api.*.rest` files next to each
doctype):

```json
{ "job_type": "Enquiry", "job_id": "ENQ109", "employee": "HR-EMP-00003", "start_time": "16:06:00" }
```

```json
"filters": [ [ "job_type", "=", "Enquiry" ], [ "job_id", "=", "ENQ109" ] ]
```

A request without `job_type` / `job_id` fails with "Missing mandatory: Job Type, Job ID", even when
it sends `enquiry`: nothing copies `enquiry` into them. Job Comments instead accepts a `mobile` in
their place (see above), and refuses a request with none of the three:

```json
{ "mobile": "9876543210", "comment": "Called back, will visit on Monday" }
```

## Patches

Both run in `post_model_sync`, after the sync has created `tabJob Type` and added the `job_type` /
`job_id` columns. They come after `migrate_enquiry_messages_to_job_comments`, so the Job Comments
rows that patch creates get a Job Type and Job ID too.

| Patch | What it does | Run again |
|-------|--------------|-----------|
| `create_job_types` | Inserts the five default Job Types with idx 5 to 1. | Skips types that already exist. |
| `set_job_type_and_id_from_enquiry` | On each of the five doctypes: `UPDATE ... SET job_type = 'Enquiry', job_id = enquiry` where `enquiry` is set and `job_id` is empty. | Skips rows that already have a Job ID. |

The backfill is a plain SQL UPDATE, so `modified` and the version history are untouched. It prints,
per doctype, how many rows it filled and how many are still without a job. The second count is
expected to be 0, as every legacy row has an `enquiry`.

## Adding a Job Type

1. As TM Admin, create a Job Type and pick the DocType as Document Type.
2. Add its name to the `link_filters` of `job_type` in all seven job doctype JSONs (the five above,
   Job Activity and Job Task), then migrate. The filter repeats the master's list, so a new Job Type stays
   out of the picker until it is added there.
3. For an Activity button on its form, add its name to `JOB_ACTIVITY_MENU_JOB_TYPES` in
   `public/js/job_activity_menu.js`.

`link_filters` only narrows the picker in the form. It isn't checked on save, so the API accepts any
Job Type that exists.

## Limitations

- **The `enquiry` field** is unused and can be dropped from the five doctypes. The controllers, the
  Job Comments form and the `.rest` samples all use `job_type` / `job_id`.
- **Enquiry has no Connections** to the job doctypes; its Activity menu opens their lists instead
  (see [Activity menu](#activity-menu)). A `links` row can't add the `job_type = "Enquiry"`
  condition, so Connections on `job_id` need an `enquiry_dashboard.py` with
  `"fieldname": "job_id"` and `"dynamic_links": {"job_id": ["Enquiry", "job_type"]}`. It can list
  all five job doctypes.
- **WhatsApp for Customer / Supplier** opens without a number, though both have a `mobile_no`.
- **Changing Job Type in the form** doesn't clear `job_id`. The link check on save catches a
  mismatched pair.

## Files

| File | What |
|------|------|
| `logicx_hr/doctype/job_type/job_type.json` | The Job Type DocType. |
| `logicx_hr/doctype/job_type/job_type.py` | Controller (no logic). |
| `logicx_hr/doctype/job_{attachment,comments,estimate,execution,location}/*.json` | `job_type`, `job_id`, the legacy `enquiry`; `title_field`. |
| `logicx_hr/doctype/job_{attachment,comments,estimate,execution,location}/*.py` | Post Job Activity against `job_type` / `job_id`. |
| `logicx_hr/doctype/job_comments/job_comments.py` | Fetches `mobile` from the Enquiry or Job Task; requires a job or a `mobile`. |
| `logicx_hr/doctype/job_comments/job_comments.js` | Marks the job or `mobile` required to match; WhatsApp button sends to `mobile`. |
| `logicx_hr/doctype/job_activity/job_activity.json` | `job_type`, `job_id`. |
| `logicx_hr/doctype/job_task/` | The Job Task DocType (`T<n>`), a default Job Type; its optional `job_type` / `job_id` put it under a job as a Sub Task. |
| `logicx_hr/doctype/*/Frappe.Api.*.rest` | REST samples using `job_type` / `job_id`. |
| `public/js/job_activity_menu.js` | The Activity button on the Enquiry, Duty Reporting, Job Task, Customer and Supplier forms. |
| `hooks.py` | Loads `job_activity_menu.js` at desk boot, through `app_include_js`. |
| `patches/create_job_types.py` | Seeds the default Job Types. |
| `patches/set_job_type_and_id_from_enquiry.py` | Backfills `job_type` / `job_id` from `enquiry`. |
| `patches/rename_sop_doctypes.py` | Replaces the SOP Item Job Type with Duty (`pre_model_sync`). |
| `patches/replace_duty_job_type_with_duty_reporting.py` | Replaces the Duty Job Type with Duty Reporting (`post_model_sync`). |
| `patches/replace_task_job_type_with_job_task.py` | Replaces the Task Job Type with Job Task (`post_model_sync`). |
| `patches.txt` | Both patches, under `post_model_sync`. |
