---
name: review-code
description: Review code for bugs, security problems and unclear parts. Use for 'review my code', 'check this file' or before sharing work.
---

1. Find what to review: the file the user named, or recent changes through `run_command` with `git diff`.
2. Read each file fully with `read_code`, and use `search_code` to see how its functions are called.
3. Look in this order: wrong results, lost data, crashes on unusual input, secrets or unchecked input, then clarity.
4. Report each problem as file and line, what goes wrong with an example input, and the fix. Put the worst first.
5. Only report what you can explain. Mark guesses as guesses. Skip matters of taste.
6. If nothing is wrong, say that. Do not change files unless the user asks.
