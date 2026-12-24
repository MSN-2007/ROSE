---
name: organize-files
description: Tidy a folder such as Downloads or Desktop. Use for clutter, duplicates, or finding what takes up space.
---

1. When space is the problem, call `file_controller` with action largest. Otherwise go on with step 2.
2. Call `sort_files` with action plan on the folder. It groups files by what they are about and moves nothing.
3. Show the plan. If a file is in the wrong group, say so, and offer to move it by hand with `file_controller`.
4. After the user agrees, call `sort_files` with action apply. One approval covers the whole plan.
5. Never delete to tidy up. List likely junk and let the user choose.
6. Finish with what moved where, and that action undo puts it all back.
