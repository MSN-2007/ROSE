---
name: organize-files
description: Tidy a folder such as Downloads or Desktop. Use for clutter, duplicates, or finding what takes up space.
---

1. Call `file_controller` with action `list` on the folder. Use `largest` when space is the problem.
2. Group the files by what they are for, not only by extension.
3. Show the plan as `from -> to` lines before moving anything.
4. After the user agrees, move files. Each move goes through approval.
5. Never delete to tidy up. List likely junk and let the user choose.
6. Finish with what moved where, so it can be undone.
