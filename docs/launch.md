# Put the app online (about 20 minutes, $0)

People open your link, sign in with Google, add their own API key and run studies. You see who uses it on the **Users** page.

Google AI Studio can't host this app: it runs Node.js only, and our server is Python. These three free services can.

## 1. Database: Neon
1. Sign up at [neon.com](https://neon.com) and create a project.
2. Click **Connect** and copy the connection string (starts with `postgresql://`). It contains a password, so paste it only into Render.

## 2. Website: Render
1. Sign up at [render.com](https://render.com) with the GitHub account that owns the repository.
2. **New > Blueprint**, pick `focus-groups-agents`, and fill in:

| Field | What to enter |
|---|---|
| `DB_URL` | The Neon connection string |
| `ADMIN_EMAILS` | Your Google email (several: separate with commas) |
| `CONTACT_EMAIL` | The email to show on the privacy page |
| `GOOGLE_CLIENT_ID` | Leave empty for now |

3. Click **Deploy** and copy the site's address, for example `https://focus-groups-agents.onrender.com`. Don't share it until sign-in is on.

## 3. Sign-in: Google
1. Open [Google Cloud > Clients](https://console.cloud.google.com/auth/clients) and create a project. If asked, fill in the app name and your email, and choose **External**.
2. **Create client > Web application**. Under **Authorized JavaScript origins** add your Render address, with no `/` at the end.
3. Copy the **Client ID** (ends in `.apps.googleusercontent.com`). You don't need the secret.
4. Under **Audience**, click **Publish app**, or only people you list as testers can sign in.
5. In Render, open **Environment**, paste it as `GOOGLE_CLIENT_ID` and save. The site restarts with sign-in on.

## 4. Check it (2 minutes)
- Open the site in a private window. It asks you to sign in.
- Sign in with your email. **Users** appears at the top and lists you.
- Add your Gemini key under **API key** and run a small study.
- Sign in with a second account. It sees no **Users** link and none of your studies.

## Good to know
- **The first visit is slow.** The free site sleeps after 15 quiet minutes and takes about a minute to wake. Open it before showing it to anyone.
- **Keep the study page open.** If the site sleeps or restarts mid-study, that study ends and must be run again.
- **Emailing people:** use **Download the mailing list** on the Users page. It has only people who ticked the box. Say who you are and how to opt out.
- **Your own AI key is never used** on a site with sign-in, even if one is set.
- **Updates:** Render updates the site after each push to GitHub that passes its checks.

Limits checked December 2026: [Render](https://render.com/docs/free), [Neon](https://neon.com/pricing).
