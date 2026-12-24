---
name: automate-routine
description: Turn something the user does repeatedly into a scheduled task. Use for 'every morning', 'each week', 'remind me regularly' or 'automatically'.
---

1. Pin down three things: what should happen, when, and what counts as done.
2. Write the prompt as a complete instruction, because it runs later without this conversation.
3. Call `schedule_task` with action `add`. Use `cron` for clock times (`30 8 * * mon-fri`) and `interval` in seconds otherwise. For one long or heavy job, such as indexing a big folder, use the schedule type idle: it runs once when nobody is using the computer.
4. Tell the user the schedule in plain words and when it first runs.
5. Mention that steps needing approval will wait for them, and that ROSE must be running.
