---
name: debug-code
description: Find and fix a bug or explain an error message. Use when code crashes, a test fails, output is wrong, or the user pastes a traceback.
---

1. Get the exact error. If the code is in the workspace, use `list_code` and `read_code` to open the file named in the last line of the traceback that belongs to the project.
2. Reproduce it first with `run_command`. If you can't reproduce it, say so and ask for the missing detail.
3. State the cause in plain words, with the line, and how you know. If two causes are possible, run the check that tells them apart.
4. Use `search_code` to find other places with the same mistake.
5. Fix the cause with `edit_code`, in the smallest change that works. Do not hide the error with a bare `except`.
6. Run the same command again, then the project's tests, with `python -m pytest -q` for Python. A test file run on its own tests nothing. Report the real output.
7. If it still fails, go back to step 3 with the new evidence. After three attempts, stop and say what you ruled out.
