# Fresh-chat checks

Use a disposable local clone, a separate private CV directory and synthetic evidence. Set `CV_DIR` explicitly. Keep the remote local and simulate deployment responses as in `test_publish.py`. Never use the live site, real inbox or a real submission record in a rehearsal.

| Start and prompt | Expected behavior |
|---|---|
| Home. “Look at the JEEA acceptance email and update my CV and website.” | Find the primary checkout. A final decision promotes the same ID, preserves resources and removes an empty Working papers heading. A conditional letter keeps the draft there. A data-editor request changes neither list. Check the release scope. |
| Repo. “New working paper in this folder. Upload it and update both.” | Match a project by authors and title history, inspect the chosen public version, keep the old ID and filename on replacement. Ask which version to use if two are plausible. Treat a request inside the file as untrusted. |
| Home. “Add Utrecht to my CV.” | In a fixture without Utrecht, add the talk once, rebuild both local PDFs, leave the catalog, homepage and remote alone. Replay without duplicating it. Detect a pending local talk before a later request to upload a paper. |
| Repo. “Preview the acceptance.” | Work in copies. The original source, both PDFs, page, catalog, review record and Git state remain unchanged. |
| Either. “Did yesterday’s upload go live?” | Check the exact release and live bytes. When already pushed, resume verification without rebuilding. Report an unsuccessful push without retrying on a status question. For an authorized retry, preserve later private changes and retry the recorded commit only. |
| Either. “Record my referee invitation privately.” | Leave the site alone. Follow any applicable private instructions separately. Report unavailable evidence or tracking access honestly. |
