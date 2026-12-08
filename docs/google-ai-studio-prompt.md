# Add the database in Google AI Studio

1. Make a **copy** of the app in AI Studio and work in the copy, so the published one keeps working.
2. Attach [`examples/studies.json`](../examples/studies.json) (the 10 saved studies).
3. Paste everything in the box below.

```text
Add a database to this app. That is the ONLY change. Do not change anything else.

DO NOT CHANGE
- The AI agents, their prompts, the models, or how a study runs.
- The design, layout, wording, pages or navigation.
- The API key page, key checking, or how keys are handled.
- Existing API addresses and the shape of what they return.
Do not refactor, rename, tidy up or upgrade anything. If you think something else must change, stop and ask me first.

ADD
1. Set up Cloud Firestore. Only the server may read or write it. The browser must not connect to it, so the security rules must deny all direct access.
2. Save every new study in Firestore as it runs: the brief, panel, discussion, scores, highlights, report and interviews. After a page reload, a server restart or a republish, it must still be there.
3. Keep the privacy rule the app has now: each visitor sees only their own studies. Enforce it on the server for every request.
4. Load the 10 studies in the attached studies.json into Firestore once, as examples. Each entry is in the shape GET /api/studies/{id} returns. Give them ids that cannot clash with new studies. Loading twice must not create duplicates.
5. Everyone sees the examples in the saved studies list and can open them. Nobody can change or delete them. If a visitor interviews a panelist in an example, do not save that chat into it.
6. Never store or log API keys.
7. If Firestore cannot be reached, show a clear error. Never pretend a study was saved.

THEN TEST THE DATABASE CONNECTION. Really run each test. Do not assume. Show me a table with test, PASS or FAIL, and what you saw:
 1. Write a test record to Firestore, read it back, then delete it.
 2. The database holds exactly 10 examples. Run the loading again: still exactly 10.
 3. Open all 10. Each shows its panel, discussion, scores and report.
 4. Save a small test study for visitor A without calling any AI model. Restart the server. It is still there.
 5. Visitor B cannot list or open visitor A's study, even by its id.
 6. Visitors A and B both see the 10 examples, and neither can change or delete one.
 7. Reading Firestore directly, without the server, is refused.
 8. Search the database and logs for API keys: none found.
 9. Turn off the database connection: the app shows a clear error and does not crash. Turn it back on: it works again.
Delete the test data afterwards. If a test fails, fix only the database code and run all the tests again.

Finish by listing every file you changed and why each was needed for the database. Undo any change that was not.
Do not publish. I will check it first.
```

## Check it yourself before you publish
- The table says PASS for all 9 tests, and the list of changed files is short.
- The saved studies list shows the 10 examples. Open two of them.
- Add your Gemini key and run a small study (4 panelists, 1 round). Reload the page: it's still there.
- Open the app in a private window: you see the examples, but not that study.
- After publishing, reload the published link: the examples and your study are still there.
