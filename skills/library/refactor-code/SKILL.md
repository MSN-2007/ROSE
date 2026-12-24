---
name: refactor-code
description: Tidy or restructure code without changing what it does. Use for 'clean up', 'refactor', 'simplify', long functions or repeated code.
---

1. Run the tests with `run_command` before touching anything. With no tests, write a few for the current behaviour first.
2. Read the code with `read_code` and find every caller with `search_code`.
3. Name the one or two changes that help most, and why. Leave the rest alone.
4. Make one change at a time with `edit_code` and run the tests after each.
5. Keep names and behaviour that other files rely on. Do not fix bugs silently: report them separately.
6. Finish with what changed and the test result.
