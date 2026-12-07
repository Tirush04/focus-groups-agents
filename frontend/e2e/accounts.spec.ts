import { expect, test, type Page } from '@playwright/test'

const ana = { email: 'ana@example.com', name: 'Ana', wants_email: false, is_admin: false }

/** A public server, and Google's button replaced by one that signs in straight away. */
async function publicSite(page: Page, start: typeof ana | null = null) {
  const site = { user: start, calls: [] as { what: string; body: unknown }[] }
  await page.route('**/api/config', r => r.fulfill({ json: { needs_key: true, google_client_id: 'client-1', contact_email: 'help@example.com', user: site.user } }))
  await page.route('**/api/studies', r => site.user ? r.fulfill({ json: [] }) : r.fulfill({ status: 401, json: { detail: 'Sign in first' } }))
  for (const [path, after] of Object.entries({ signin: ana, signout: null, me: undefined })) {
    await page.route(`**/api/${path}`, r => {
      site.calls.push({ what: `${r.request().method()} ${path}`, body: r.request().postDataJSON() })
      if (after !== undefined) site.user = after
      if (r.request().method() === 'DELETE') site.user = null
      return r.fulfill({ status: 204 })
    })
  }
  await page.route('https://accounts.google.com/gsi/client', r => r.fulfill({ contentType: 'text/javascript', body: `
    let done; window.google = { accounts: { id: {
      initialize: o => { if (o.client_id !== 'client-1') throw Error('wrong id'); done = o.callback },
      renderButton: el => { el.innerHTML = '<button>Continue with Google</button>'; el.onclick = () => done({ credential: 'google-says-ana' }) },
    } } }` }))
  return site
}

test('a visitor signs in, and is emailed only if they tick the box', async ({ page }) => {
  const site = await publicSite(page)
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Run focus group' })).toHaveCount(0)
  await expect(page.getByRole('checkbox')).not.toBeChecked()
  await page.getByRole('checkbox', { name: /Email me/ }).check()
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page.getByRole('link', { name: 'add your API key' })).toBeVisible()
  expect(site.calls).toEqual([{ what: 'POST signin', body: { credential: 'google-says-ana', wants_email: true } }])
  await expect(page.getByRole('link', { name: 'Users' })).toHaveCount(0)  // not the owner
})

test('a refused sign-in says why', async ({ page }) => {
  await publicSite(page)
  await page.route('**/api/signin', r => r.fulfill({ status: 400, json: { detail: "Google didn't confirm that sign-in. Try again" } }))
  await page.goto('/')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page.getByRole('alert')).toContainText("didn't confirm")
})

test('if Google is blocked, the page says so', async ({ page }) => {
  await publicSite(page)
  await page.route('https://accounts.google.com/gsi/client', r => r.abort())
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText("Couldn't load Google")
})

test('the privacy page is readable before signing in', async ({ page }) => {
  await publicSite(page)
  await page.goto('/')
  await page.getByRole('link', { name: 'Privacy' }).first().click()
  await expect(page.getByRole('heading', { name: 'Privacy' })).toBeVisible()
  await expect(page.getByText('help@example.com')).toBeVisible()
})

test('signing out forgets the saved key and asks for sign-in again', async ({ page }) => {
  await publicSite(page, ana)
  await page.addInitScript(() => { if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1'); localStorage.setItem('model-key', '{"provider":"gemini","key":"k"}') } })
  await page.goto('/account')
  await expect(page.getByText('ana@example.com')).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible()
  expect(await page.evaluate(() => localStorage.getItem('model-key'))).toBeNull()
})

test('email choice can change, and deleting the account asks first', async ({ page }) => {
  const site = await publicSite(page, ana)
  await page.goto('/account')
  await page.getByRole('checkbox', { name: /Email me/ }).check()
  await expect(page.getByText('Saved')).toBeVisible()
  expect(site.calls.at(-1)).toEqual({ what: 'PATCH me', body: { wants_email: true } })

  page.once('dialog', d => d.dismiss())
  await page.getByRole('button', { name: 'Delete my account' }).click()
  expect(site.calls).toHaveLength(1)
  page.once('dialog', d => d.accept())
  await page.getByRole('button', { name: 'Delete my account' }).click()
  await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible()
  expect(site.calls.at(-1)!.what).toBe('DELETE me')
})

test('an ended session returns to the sign-in page, without an access-token prompt', async ({ page }) => {
  const site = await publicSite(page, ana)
  page.on('dialog', () => { throw new Error('no prompts expected') })
  await page.goto('/account')
  site.user = null
  await page.getByRole('link', { name: 'Focus Groups Agents' }).click()
  await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible()
})

test('the owner sees who uses the app, on a phone too', async ({ page }) => {
  await publicSite(page, { ...ana, is_admin: true })
  await page.route('**/api/admin/users', r => r.fulfill({ json: [
    { email: 'ben@example.com', name: 'Ben', wants_email: true, created_at: 1796500000, last_seen: 1796590000, visits: 3, studies: 2 },
    { email: 'cy@example.com', name: 'Cy', wants_email: false, created_at: 1796500000, last_seen: 1796580000, visits: 1, studies: 0 }] }))
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto('/')
  await page.getByRole('link', { name: 'Users' }).click()
  await expect(page.getByText('2 people, 2 studies. 1 agreed to be emailed.')).toBeVisible()
  await expect(page.getByRole('row', { name: /ben@example.com/ })).toContainText('Yes')
  await expect(page.getByRole('link', { name: 'Download the mailing list' })).toHaveAttribute('href', '/api/admin/users.csv')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('a server that is still waking up shows a message, not a half-working page', async ({ page }) => {
  await publicSite(page)
  await page.route('**/api/config', r => r.fulfill({ status: 502 }))
  await page.goto('/')
  await expect(page.getByRole('alert')).toContainText("Can't reach the server")
  await page.unroute('**/api/config')
  await publicSite(page)
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible()
})

test('a private server never asks anyone to sign in', async ({ page }) => {
  await page.route('**/api/config', r => r.fulfill({ json: { needs_key: false, google_client_id: '', contact_email: '', user: null } }))
  await page.route('**/api/studies', r => r.fulfill({ json: [] }))
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Run focus group' })).toBeEnabled()
  for (const name of ['Account', 'Users', 'Privacy']) await expect(page.getByRole('link', { name })).toHaveCount(0)
})
