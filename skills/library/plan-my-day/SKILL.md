---
name: plan-my-day
description: Build a realistic plan for today or tomorrow from calendar, mail and tasks. Use for 'plan my day', 'what should I do', or feeling overloaded.
---

1. Call `read_connector` with source `calendar`, then `gmail`. Skip any that are not connected.
2. Call `schedule_task` with action `list` for what is already scheduled.
3. Ask for the user's top one to three outcomes if they have not said.
4. Lay out fixed events first, then place the hardest work in the longest free block.
5. Leave at least a quarter of the free time empty.
6. Show the plan as a short timed list. Offer reminders for the items that need one.
