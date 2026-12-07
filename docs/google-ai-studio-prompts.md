# Google AI Studio prompts

Two prompts that turn this repository into a public website where each person signs in and uses their own AI key.
Paste Prompt 1, get it working, then paste Prompt 2.

## Before you start

1. **Use a personal Gmail account.** School and work Google accounts can't use AI Studio's free publishing.
2. Open [AI Studio Build](https://aistudio.google.com/apps). Click **+** (Add files), then **Import from GitHub**, and choose this repository.
3. Paste Prompt 1.
4. **Don't sync the result to this repository's `main` branch.** AI Studio rebuilds the backend, so syncing would
   overwrite the version that works. If you sync, link a new repository.

---

## Prompt 1: the app, with everyone's own key

```text
Rebuild this imported project as a web app that runs fully in AI Studio: a React client and a Node.js (TypeScript) server. AI Studio can't run the Python backend, so port it. Read the code first. Keep the existing React screens, wording and styling, and change only what this prompt asks for.

THE MOST IMPORTANT RULE: BRING YOUR OWN KEY
- Every visitor uses their own API key. Never call a model with my key.
- Do not read process.env.GEMINI_API_KEY anywhere, not even as a fallback. If AI Studio adds it, leave it unused. With no visitor key, return HTTP 400 "Add your API key first".
- Keep the "Use your own API key" page (frontend/src/pages/ApiKey.tsx, at /key): choose Google Gemini or Anthropic Claude, a password field, a "Get a key" link, a "Remember it on this computer" checkbox that is OFF by default, and a Remove key button.
- "Check and save" first tests the key with a free call that fetches the model's details. If refused, say so plainly and don't save it.
- Store the key only in the browser: sessionStorage, or localStorage if Remember is ticked. Send it only to our own server, in the X-LLM-Provider and X-LLM-Key headers, and only on requests that call a model.
- The server uses the key for that one request. Never write it to a database, file, log, URL, error message or cookie. Never log request headers. Reject keys that don't match ^[A-Za-z0-9_.-]{10,500}$.
- Until a key is saved, disable "Run focus group" and link to the key page.

MODELS
- Gemini: the @google/genai package, model gemini-3.5-flash-lite.
- Claude: the @anthropic-ai/sdk package, model claude-opus-5-5. Don't send a "thinking" setting, an assistant prefill or a forced tool choice. Show "we estimate about $1 a study" on the key page.
- Structured JSON output for every role that returns data, checked against schemas ported from backend/app/schemas.py (use zod).
- Read the effort for each role from the Python code: panelists, votes and highlights low; analyst, recruiter and moderator medium; report high.
- At most 3 model calls at once per visitor. 90-second timeout per call, up to 3 attempts. Back off and retry on 429, 500 and 503. Don't resend a call that has already streamed text.

SERVER: STATELESS
The server may restart or run as several copies, so keep no study in its memory. Make one endpoint per AI role; the browser runs the study and calls them in order:
  POST /api/key/check, /api/analyze, /api/recruit, /api/react, /api/moderate, /api/answer, /api/highlights, /api/vote, /api/report, /api/interview
Stream react, answer, report and interview.

Each role must receive ONLY these inputs. This is a core design decision, so don't send extra "for context":
- analyze: the full brief and the optional PDF. The only role that sees them.
- recruit: the study plan.
- react (first reaction): product name, summary, that panelist's own profile. No transcript: first reactions are blind.
- moderate: product name, summary, research questions, the panel list (name, segment, stance only), transcript so far, round number.
- answer: product name, summary, that panelist's own profile, transcript so far, the question.
- highlights: product name, summary, names, only the newest answers.
- vote: product name, summary, that panelist's own profile, the transcript. Never other votes.
- report: the study plan, names with segment and stance, the transcript, all votes, the calculated statistics.
- interview: product name, summary, that panelist's own profile, the transcript, earlier messages with that panelist.

Copy every prompt in backend/app/prompts.py and backend/app/study.py word for word. Don't rewrite or shorten them.

THE STUDY, IN ORDER
1. Brief: 20 to 20,000 characters, optional PDF up to 10 MB, 4-12 panelists (default 8), 1-5 rounds (default 3).
2. Analyze, then recruit. Fail clearly if there are too few panelists; trim extras.
3. REVIEW GATE: stop completely. The person can edit the summary, research questions, the "free to use" checkbox and every panelist, or remove panelists (at least 4 stay). Make no model call until they press "Approve and start discussion". Everything after uses their edits.
4. First reactions from everyone.
5. Rounds: the moderator picks one question and 2-5 panelists, who answer one at a time in that order. Show the moderator's reason as "Why this question". Ignore invalid or repeated panelists; if none are valid, everyone answers.
6. Vote. For free products use FREE_EXIT_POLL and the "likelihood to use" labels.
7. Report. Plain code, never the model, calculates the averages (backend/app/report.py).
8. Interviews with any panelist.
Run highlights in the background. If they fail, the study carries on.

PLAIN-CODE CHECKS TO PORT EXACTLY
- backend/app/highlights.py: drop any highlight whose quote isn't word for word in that panelist's own answer.
- backend/app/quotes.py: check every report quote of 4 or more words, show "X of Y found word for word", list any not found, and show who said each one.

SAVING
Save each study in the browser (IndexedDB) after every step. A reload should reopen it, and an interrupted study should offer "Continue" from the last finished step. Never save the PDF or the API key with a study.

KEEP: the Live room, the mood meter, Call the room, Download PDF, "What each AI role receives", the privacy warning, the phone layout and the reduced-motion support. Never load remote images from model output, and never render raw HTML from it.

WHEN DONE, test these and tell me the result of each:
1. With no key saved, a study can't start and the server returns 400.
2. A made-up key is refused with a clear message.
3. Searching the code for GEMINI_API_KEY finds no use of it.
4. After approval, the edited research questions appear in the moderator's input, and the originals don't.
5. Reloading at the review gate keeps the study.
6. The first-reaction request contains no transcript.
If something can't be built as described, tell me instead of quietly simplifying it.
```

---

## Prompt 2: sign-in and a list of users

```text
Add sign-in and a user list to this app with Firebase Authentication (Sign in with Google) and Firestore. Change nothing else, and keep every bring-your-own-key rule.

SIGN-IN
- Anyone can read the home page. Running a study, or opening a saved one, requires Sign in with Google. Ask for name and email only, no other Google permissions.
- Above the sign-in button say: "We keep your name, email, when you visit and how many studies you run, so we can see who uses the app. We don't read your studies."
- After the first sign-in, show one checkbox, NOT ticked by default: "Email me about this app. I can stop at any time." People can continue either way.
- Add an Account page: change the email choice, see their user ID, sign out, and delete their account with all its data.
- Add a short /privacy page saying what is kept and why, that API keys are never saved on our servers, that briefs and replies go to the AI provider they choose, and how to delete everything. Link it in the footer.
- The server must verify the Firebase ID token on every model request.

WHAT TO SAVE IN FIRESTORE
- users/{uid}: name, email, firstSeen, lastSeen, visits, studiesRun, emailOptIn, emailOptInAt. Count at most one visit per 30 minutes.
- users/{uid}/studies/{id}: that person's studies, replacing browser-only saving so they can reopen them on any device. Offer to bring in studies already saved in this browser.
- Never save API keys, PDFs, IP addresses or precise location.

ADMIN PAGE at /admin, for me only
- I am an admin if the document admins/{my user ID} exists. I'll create it by hand in the Firebase console. Nobody can create one from the app, and no admin email goes in the code.
- Show total users, new users this week and studies run, then a searchable table: name, email, first seen, last seen, visits, studies run, email opt-in.
- "Download email list (CSV)" contains ONLY people who opted in. Protect against spreadsheet formulas in names by putting ' before values starting with = + - or @.
- Admins can't open anyone's studies. Don't send any emails from the app.

FIRESTORE SECURITY RULES (write and deploy them; hiding a button is not security)
- Deny everything by default.
- users/{uid}: a person can read, write and delete only their own. Allow only the fields listed above, and the email must equal request.auth.token.email. Admins can read all and edit none.
- users/{uid}/studies/**: only that person. Not admins.
- admins/{uid}: a person can check only whether their own exists. No writes from the app.

WHEN DONE, test these and tell me the result of each:
1. Signed out, a model request returns 401.
2. Person A can't read person B's profile or studies.
3. A normal user can't open /admin, list users, or create an admins document.
4. Someone who didn't tick the email box isn't in the CSV.
5. Deleting an account removes the profile and its studies.
Then give me step-by-step instructions for making myself the admin.
```

---

## After both prompts work

1. Open the app's Account page, copy your user ID, and follow AI Studio's steps to add it under `admins` in the Firebase console.
2. Try it in a private window with a different Google account and a different key.
3. Click **Publish**. The free tier allows two apps.
