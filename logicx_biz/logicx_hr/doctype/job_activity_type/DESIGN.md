# Job Activity Type

What posted a Job Activity. Job Activity is a job's timeline: Job Comments, Job Execution, Job
Location, Job Estimate and Job Attachment each post a row to it when they are saved, and so does a
Job Task put under the job, its Sub Task (see [Job Task](#job-task)). Every row names
its job through **Job Type** + **Job ID** (see [../job_type/DESIGN.md](../job_type/DESIGN.md)), and
the record that posted it through two more fields: **Job Activity Type**, which says what kind of
record it is, and **Job Activity ID**, the record itself.

| DocType | Module | Purpose |
|---------|--------|---------|
| **Job Activity Type** | LogicX HR | One row = one kind of record that posts Job Activity, named after the DocType it stands for. |
| **Job Activity** | LogicX HR | One row = one entry in a job's timeline: the job, the record that posted it, and the text. |
| **Job Comments**, **Job Execution**, **Job Location**, **Job Estimate**, **Job Attachment**, **Job Task** | LogicX HR | Post a Job Activity row against their job, through `add_job_activity()`. A Job Task's job is optional. |

## How it works

```
Job Activity JOBACT31
   job_type          = "Enquiry"        ------> Job Type "Enquiry"
   job_id            = "ENQ109"         ------> Enquiry "ENQ109"                   (the job)
   job_activity_type = "Job Execution"  ------> Job Activity Type "Job Execution"
   job_activity_id   = "JOBEXE7"        ------> Job Execution "JOBEXE7"            (what posted it)
```

`job_activity_id` is a Frappe **Dynamic Link** whose `options` is `job_activity_type`, the same way
`job_id` reads its DocType from `job_type`. A Job Activity Type's name must therefore be an exact
DocType name, which is why it is named after its `document_type` field, a Link to DocType. On save,
Frappe checks that `job_activity_id` exists in the DocType named by `job_activity_type`.

## Job Activity Type

Naming: `field:document_type`, so the name is the DocType's name, e.g. `Job Comments`. Rename is off:
a renamed Job Activity Type would no longer match its DocType.

| Field | Label | Type | Notes |
|-------|-------|------|-------|
| `document_type` | Document Type | Link -> DocType, reqd, unique | The DocType that a Job Activity ID of this type points at. |

Sort: `idx` descending, like Job Type. The list view follows it, so the seeded types keep the order
below. Job Activity Types added through the UI get idx 0 and sort last.

Permissions, as on Job Type:

- **TM User:** read, select, report, export, email and print.
- **TM Admin:** full rights, plus permlevel 1.

### Default Job Activity Types

Seeded by the `create_job_activity_types` patch, in this order; a site that ran it before Job Task
was listed gets Job Task from `create_job_task_job_activity_type`, last. Each one's controller
posts a Job Activity from `on_update` when one of its trigger fields changes, except Job
Execution's, which posts from its start / stop / cancel methods:

| Job Activity Type | Job Activity ID looks like | Posts when | Activity Details |
|-------------------|----------------------------|------------|------------------|
| Job Comments | `JOBCOM5` | `job_type`, `job_id` or `comment` changes | The comment, as written |
| Job Execution | `JOBEXE7` | `start_execution`, `stop_execution` or `cancel_execution` runs | See [Job Execution](#job-execution) |
| Job Location | `JOBLOC3` | `job_type`, `job_id`, `latitude` or `longitude` changes | "Location captured by {employee} at {date} {time}: {url}" |
| Job Estimate | `ESTIMATE4` | `item_name`, `supplier` or `date` changes | "Estimate for {item} is received from {supplier} on {date}" |
| Job Attachment | `JOBATT2` | `job_type`, `job_id` or `document` changes, and `document` is set | "Photo / Document attached by {employee} at {date} {time}: {url}" |
| Job Task | `T12` | `job_type` or `job_id` changes, and both are set | "Sub Task {name}: {title}" |

On insert, Frappe treats every field as changed, so every new record posts its row. Each later save
that changes a trigger field posts another one.

All six are LogicX HR doctypes, so the patch has no type to skip.

### Job Task

A Job Task (`doctype/job_task`) is a job itself, a default Job Type, and may also be put under a
job, through its own optional **Job Type** + **Job ID**: it is then that job's **Sub Task**. Any
job can have one: an Enquiry, a Duty Reporting, a Customer, a Supplier, or another Job Task. A Job
Task under none stands alone, and posts nothing.

`JobTask.validate_job` takes Job Type and Job ID both, or neither, and refuses a Job Task under
itself. It doesn't follow a chain, so T1 under T2 under T1 is allowed.

The row it posts names it by ID and Title, as it was when put under the job: a later Title change
posts nothing, and moving it to another job posts a row there.

```
Job Activity JOBACT40
   job_type          = "Enquiry"   ------> the Enquiry the Job Task is under
   job_id            = "ENQ109"
   job_activity_type = "Job Task"
   job_activity_id   = "T12"       ------> Job Task "T12", the Sub Task
   activity_details  = "Sub Task T12: Renew the AMC"
```

### Job Execution

A Job Execution posts a row each time it is started, stopped or cancelled, plain text, a line per
line:

| Status | Posted by | Activity Details |
|--------|-----------|------------------|
| Running | `start_execution` | `Checked-in` |
| Cancelled | `cancel_execution` | `CANCELLED the last check-in.`, then the Cancel Details |
| Completed | `stop_execution` | The lines below, then the Action Details |

```
Action Hours : 1:30
Started      : 02-11-2026 5:07 PM
Location     : https://www.google.com/maps/search/?api=1&query=13.0826802%2C80.2707184
Action one is done
Action two is done
```

Action Hours are Hours as h:mm. Started is Date and Start Time, the date in the system's format.
Location is a Google Maps link to Latitude and Longitude, as Job Location links its pin; without
a location (0, 0) the line is left out.

A save on the form, whatever it changes, posts nothing.

## The Job Activity fields

Naming: `JOBACT.#`. Title: `job_id`. Sort: `creation` descending, newest first.

| Field | Label | Type | Notes |
|-------|-------|------|-------|
| `job_type` | Job Type | Link -> Job Type, reqd | The job's kind, as on the job doctypes (see [../job_type/DESIGN.md](../job_type/DESIGN.md)). In list view and standard filters. |
| `job_id` | Job ID | Dynamic Link (`options: job_type`), reqd | The job. In list view and standard filters. |
| `job_activity_type` | Job Activity Type | Link -> Job Activity Type, read-only, no copy | The kind of record that posted the row. In list view and standard filters. |
| `job_activity_id` | Job Activity ID | Dynamic Link (`options: job_activity_type`), read-only, no copy | The record that posted the row. In standard filters. |
| `activity_details` | Activity Details | Text Editor | The text. In list view. |

`job_activity_type` and `job_activity_id` are optional. A Job Activity entered by hand has no
source, and Frappe hides the two read-only fields while they are empty. "No copy" keeps a duplicated
row from claiming the original's source.

Permissions:

- **TM User:** read, create, write, select, report, export, email, print and share. No delete.
- **TM Admin:** full rights, plus permlevel 1.

## Posting

`add_job_activity(job_type, job_id, activity_details, job_activity_type, job_activity_id)` in
`job_activity.py` inserts the row, ignoring permissions. Each of the six doctypes calls it from its
`post_job_activity()`, passing its own `job_type` / `job_id` and then `self.doctype` / `self.name`.
The row's owner is the user who saved, which is how a reader tells who posted it:

```python
add_job_activity(self.job_type, self.job_id, activity_details, self.doctype, self.name)
```

It posts nothing while `job_type`, `job_id` or `activity_details` is empty.

Renaming a source record keeps its rows pointing at it, as Frappe's rename also updates Dynamic
Links.

## An Enquiry's Status

A Job Activity added to an Enquiry on **New** or **Re-open** moves it to **Open**, whatever posted
the row, a row entered by hand included: `JobActivity.on_update` calls `open_on_job_activity()` in
`enquiry.py`. A row moved onto such an Enquiry from another job counts as added. Other Statuses and
other Job Types are left alone, and deleting the row doesn't move the Status back.

A Job Task's Status is an Enquiry Status too, so the same holds for a Job Task: `OPENED_JOB_TYPES`
in `enquiry.py` lists the two Job Types.

It writes the Status with `db_set`, not a save, so posting activity can't fail on the Enquiry's own
validation and doesn't touch its Enquiry Daily Role rows. `modified` still changes, so a form open
on the old Status can't overwrite it, and a Version row puts the change on the Enquiry's timeline.

The `set_new_enquiries_with_job_activity_to_open` patch brings existing Enquiries into line: New
with a Job Activity goes to Open, and Re-open stays as it is.

## Deleting a source record

Frappe's link check on delete follows Dynamic Links too. A Job Comments, Job Execution, Job
Location, Job Estimate, Job Attachment or Job Task that has posted activity can't be deleted while
its Job Activity rows exist: "Cannot delete or cancel because Job Execution JOBEXE7 is linked with Job
Activity JOBACT31". A TM Admin deletes those rows first.

Adding `"Job Activity"` to `ignore_links_on_delete` in `hooks.py` would lift the check, for
`job_id` as well as `job_activity_id`.

## Adding a Job Activity Type

1. As TM Admin, create a Job Activity Type and pick the DocType as Document Type.
2. In that DocType's controller, build the text and call `add_job_activity()` from `on_update`,
   passing the job and `self.doctype` / `self.name`.

The two fields are read-only, so there is no `link_filters` list to extend. `create_job_activity_types`
runs once per site, so a type that every site needs is seeded by a patch of its own.

## Patches

All three run in `post_model_sync`, after the sync has created `tabJob Activity Type` and
`tabJob Activity`. The first two run after `set_job_type_and_id_from_enquiry`, so the Job Comments
rows they copy have a Job Type and Job ID.

| Patch | What it does | Run again |
|-------|--------------|-----------|
| `create_job_activity_types` | Inserts the six default Job Activity Types with idx 6 to 1. | Skips types that already exist. |
| `create_job_task_job_activity_type` | Inserts Job Task with idx 0, after the five a site already had. | Skips it when it exists. |
| `copy_job_comments_to_job_activity` | Copies every Job Comments row that has text (comments, replies and auto-generated rows) to a new Job Activity with the same Job Type, Job ID and text, Job Activity Type `Job Comments` and Job Activity ID the row's name. It keeps the row's owner and timestamps. The Job Comments rows stay. | Skips rows whose copy (same Job Type, Job ID and creation time) already exists. |

The copy inserts with `db_insert()`, so no validation or hooks run and nothing new is posted. It
goes oldest first, so the `JOBACT.#` numbers follow the timeline. It prints how many rows it copied,
how many it skipped and how many had no job.

## Files

| File | What |
|------|------|
| `logicx_hr/doctype/job_activity_type/job_activity_type.json` | The Job Activity Type DocType. |
| `logicx_hr/doctype/job_activity_type/job_activity_type.py` | Controller (no logic). |
| `logicx_hr/doctype/job_activity/job_activity.json` | The Job Activity DocType. |
| `logicx_hr/doctype/job_activity/job_activity.py` | `add_job_activity()`. |
| `logicx_hr/doctype/job_{attachment,comments,estimate,execution,location,task}/*.py` | `post_job_activity()`: build the text and call `add_job_activity()`. |
| `logicx_hr/doctype/job_task/job_task.py` | Also `validate_job()`: Job Type and Job ID both or neither, and not itself. |
| `patches/create_job_activity_types.py` | Seeds the default Job Activity Types. |
| `patches/create_job_task_job_activity_type.py` | Adds Job Task on a site that ran the seeding before it was listed. |
| `patches/copy_job_comments_to_job_activity.py` | Copies the Job Comments rows to Job Activity. |
| `patches.txt` | The three patches, under `post_model_sync`. |
