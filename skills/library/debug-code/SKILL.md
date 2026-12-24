---
name: debug-code
description: Find and fix a bug or explain an error message. Use when code crashes, gives wrong output, or the user pastes a traceback.
---

1. Get the exact error and the code. Read the file with `file_controller` (action `read`) if you were given a path.
2. Say what the error means in plain words and point to the line that causes it.
3. State the cause and how you know. If two causes are possible, name the check that tells them apart.
4. Fix the cause, not the symptom. Do not hide errors with a bare `except`.
5. Use `code_helper` to edit and run it. Report the real output.
6. If the fix did not work, say so and go back to step 3 with the new evidence.
