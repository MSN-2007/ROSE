---
name: write-tests
description: Write automated tests for existing code. Use for 'add tests', 'write unit tests', 'test this function' or raising coverage.
---

1. Use `list_code` and `search_code` to find the existing tests. Follow their framework, folder and naming. With none, use pytest for Python and node's built-in test runner for JavaScript.
2. Read the code with `read_code`. List what it promises: normal cases, empty and zero, limits, bad input, errors raised.
3. Write one test per promise with `write_code`, named after the behaviour. Work out the expected value yourself. Never copy it from the program's output.
4. Use temporary files and stand-ins for the network, the clock and accounts.
5. Run them with `run_command`.
6. If a test shows a real bug, say so and leave the test failing until the user decides. Do not change the test to pass.
