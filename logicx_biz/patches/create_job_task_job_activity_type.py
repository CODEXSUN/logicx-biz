"""Add "Job Task" to the Job Activity Types.

A Job Task under a job -- its Job Type + Job ID, both optional -- is that job's Sub Task, and
posts a line to the job's Job Activity when it is put under it (JobTask.post_job_activity). The
Job Activity names the Job Task through Job Activity Type "Job Task", which has to exist for
Frappe's link check to pass.

create_job_activity_types lists it too, but has already run on existing sites. idx 0 puts it
last in the list view, after the five seeded there with idx 5 to 1. Skips a site that has it.
Runs after the model sync, which adds the Job Task's Job Type and Job ID.
"""

from logicx_biz.patches.create_job_activity_types import create_job_activity_type


def execute():
	create_job_activity_type("Job Task", idx=0)
