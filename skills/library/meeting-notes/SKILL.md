---
name: meeting-notes
description: Turn a transcript, recording notes or rough jottings into clean meeting notes. Use for minutes, summaries and action items.
---

1. For a meeting that is about to start, use `meeting` with action start, and stop when the user says it is over. It writes the notes itself.
   For anything else, read the source fully first. Use `file_processor` for a file.
2. Write four parts: decisions, action items (owner, task, date), open questions, short summary.
3. Only list an owner or date that was actually said. Otherwise write 'unassigned' or 'no date'.
4. Keep disagreements visible.
5. Offer to save it with `obsidian` and to set reminders for dated items.
