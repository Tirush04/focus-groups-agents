import { expect, test, type Page } from '@playwright/test'

const persona = (name: string, stance: string) => ({
  name, age: 27, occupation: 'PhD student', location: 'Boston', segment: 'budget',
  background: `${name} lives on a stipend and cooks for one.`, attitudes: 'Watches every dollar.',
  buying_behavior: 'Compares prices before subscribing.', stance, speaking_style: '',
})
const personas = [persona('Priya Patel', 'skeptic'), persona('Marcus Vance', 'supporter'), persona('Liam Chen', 'neutral'), persona('Ana Ruiz', 'skeptic')]
const spec = { product_name: 'MealMate', summary: 'AI meal planner, $12/mo', target_audience: 'grad students',
  research_questions: ['Would you pay $12 a month?', 'What would you need to trust the plans?'], segments: ['budget'] }
const highlights = [
  { persona: 0, round: 0, kind: 'bad', label: 'Price feels high', quote: '$12 is a lot on a stipend' },
  { persona: 1, round: 0, kind: 'good', label: 'Saves planning time', quote: 'it would cut my planning in half' },
  { persona: 0, round: 0, kind: 'bad', label: 'One more app', quote: 'another app to manage' },
  { persona: 2, round: 0, kind: 'idea', label: 'Free student tier', quote: 'a free tier for students' },
]
const answers = [
  { type: 'turn', round: 0, persona: 0, kind: 'answer', text: 'Honestly $12 is a lot on a stipend, and it is another app to manage.' },
  { type: 'turn', round: 0, persona: 1, kind: 'answer', text: 'I like it: it would cut my planning in half.' },
]
const running = [
  { type: 'status', status: 'running', panel_size: 4, rounds: 2, started_ms: Date.now() - 95_000 },
  { type: 'spec', spec },
  { type: 'phase', phase: 'panel' },
  { type: 'personas', personas },
  { type: 'phase', phase: 'reactions' },
  { type: 'turn', round: 0, persona: null, kind: 'question', text: 'First reactions?', why: 'Start broad' },
  ...answers,
  { type: 'highlights', items: highlights },
  { type: 'phase', phase: 'rounds', round: 1 },
  { type: 'turn_start', persona: 2 },
  { type: 'delta', persona: 2, text: 'What if there were a free tier for students?' },
]
const finished = [
  ...running.slice(0, -3),
  { type: 'phase', phase: 'vote' },
  { type: 'scores', scores: [
    { persona: 0, purchase_intent: 2, willingness_to_pay: '$5', top_driver: '', top_objection: 'price', objection_type: 'price', quote: '' },
    { persona: 1, purchase_intent: 4, willingness_to_pay: '$12', top_driver: '', top_objection: 'trust', objection_type: 'trust', quote: '' }] },
  { type: 'phase', phase: 'report' },
  { type: 'report', markdown: '## Executive summary\nPrice is the main barrier.',
    quotes: [{ quote: '$12 is a lot on a stipend', said_by: 'Priya Patel' }, { quote: 'nobody ever said this', said_by: null }] },
  { type: 'status', status: 'done' },
  { type: 'cost', usd: 0.84 },
  { type: 'end' },
]

const config = (page: Page) => page.route('**/api/config', route => route.fulfill({ json: { needs_key: false, google_client_id: '', contact_email: '', user: null } }))

async function serve(page: Page, events: object[]) {
  await config(page)
  await page.route('**/api/studies', route => route.request().method() === 'POST'
    ? route.fulfill({ status: 201, json: { id: 1 } }) : route.fulfill({ json: [] }))
  await page.route('**/api/studies/1/events', route => route.fulfill({
    contentType: 'text/event-stream', body: events.map(e => `data: ${JSON.stringify(e)}\n\n`).join(''),
  }))
}

test('live room: progress, who is speaking, highlights, mood and the game', async ({ page }) => {
  await serve(page, running)
  await page.goto('/studies/1')

  await expect(page.getByText('Discussion, round 1 of 2')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Speaking now' })).toContainText('Liam Chen')
  await expect(page.getByRole('region', { name: 'Speaking now' })).toContainText('free tier for students')
  await expect(page.getByRole('region', { name: 'Speaking now' })).toContainText('Why this question: Start broad')
  await expect(page).toHaveTitle(/Discussion, round 1 of 2 · MealMate/)

  const board = page.getByRole('region', { name: "What they're saying" })
  await expect(board.getByText('Price feels high')).toBeVisible()
  await expect(board.getByText('Saves planning time')).toBeVisible()
  await expect(board.getByText('Free student tier')).toBeVisible()
  await expect(board.getByText('Your app could be…')).toBeVisible()
  await expect(board.getByText('Room mood:')).toContainText('Worried')  // 2 worries vs 1 plus

  await page.getByRole('radio', { name: '3', exact: true }).check({ force: true })
  await page.getByLabel('Toughest critic').selectOption({ label: 'Priya Patel' })
  await page.getByRole('radio', { name: 'The price' }).check({ force: true })

  await page.reload()  // the calls survive a reload
  await expect(page.getByRole('radio', { name: '3', exact: true })).toBeChecked()
  await expect(page.getByLabel('Toughest critic')).toHaveValue('0')
  await expect(page.getByRole('radio', { name: 'The price' })).toBeChecked()
})

test('review gate: edit the plan, remove a panelist, approve', async ({ page }) => {
  const five = [...personas, persona('Zed Extra', 'neutral')]
  await page.setViewportSize({ width: 390, height: 844 })
  await serve(page, [...running.slice(0, 3), { type: 'personas', personas: five }, { type: 'status', status: 'review' }])
  let sent: any = null
  await page.route('**/api/studies/1/approve', route => { sent = route.request().postDataJSON(); return route.fulfill({ status: 204 }) })
  await page.goto('/studies/1')
  await expect(page).toHaveTitle(/Waiting for your review/)
  await page.getByLabel('What the moderator should find out').fill('Is it safe?\n\nIs it worth it?')
  await page.getByLabel(/free to use/).check()
  await page.getByRole('button', { name: 'Remove Zed Extra' }).click()
  await expect(page.getByRole('button', { name: 'Remove Priya Patel' })).toBeDisabled()
  await page.getByText('Priya Patel, 27').click()
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Priya P.')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.getByRole('button', { name: 'Approve and start discussion' }).click()
  await expect.poll(() => sent).toMatchObject({ is_free: true, summary: spec.summary, research_questions: ['Is it safe?', 'Is it worth it?'] })
  expect(sent.personas.map((p: any) => p.name)).toEqual(['Priya P.', 'Marcus Vance', 'Liam Chen', 'Ana Ruiz'])
})

test('live room fits a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await serve(page, running)
  await page.goto('/studies/1')
  await expect(page.getByText('Room mood:')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})

test('finished study: reveal, highlighted words, report and interview', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('guess:1', JSON.stringify({ avg: 2, critic: 0, complaint: 'price' })))
  await serve(page, finished)
  await page.route('**/api/studies/1/personas/0/chat', route => route.fulfill({
    contentType: 'text/plain', body: 'Maybe at $6 with a student discount.',
  }))

  await page.goto('/')
  await page.getByPlaceholder(/What it is, who it.s for/).fill('An AI meal-planning app for grad students at $12/month.')
  await page.getByRole('button', { name: 'Run focus group' }).click()

  await expect(page).toHaveURL(/\/studies\/1$/)
  await expect(page.getByTestId('status')).toHaveText('done · $0.84')
  await expect(page.getByText('You read the room: 2 of 3')).toBeVisible()  // average missed (mean 3), critic and complaint right
  await expect(page.getByText('Price is the main barrier.')).toBeVisible()
  await expect(page.getByTestId('quote-check')).toContainText('1 of 2 found')
  await expect(page.getByText('“nobody ever said this”')).toBeVisible()
  await expect(page).toHaveTitle(/Report ready · MealMate/)
  await expect(page.getByRole('button', { name: 'Download PDF' })).toBeVisible()
  await expect(page.locator('article img')).toHaveCount(0)  // model output can't load remote images

  await page.getByText(/Full transcript/).click()
  await expect(page.locator('mark.hl-bad').first()).toHaveText('$12 is a lot on a stipend')
  await expect(page.locator('mark.hl-good')).toHaveText('it would cut my planning in half')

  await page.getByPlaceholder(/Ask Priya/).fill('What price would work?')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page.getByText('Maybe at $6 with a student discount.')).toBeVisible()
})

test('shows a validation error from the API', async ({ page }) => {
  await config(page)
  await page.route('**/api/studies', route => route.request().method() === 'POST'
    ? route.fulfill({ status: 422, json: { detail: 'Attachment must be a PDF under 10 MB' } })
    : route.fulfill({ json: [] }))
  await page.goto('/')
  await page.getByPlaceholder(/What it is, who it.s for/).fill('An AI meal-planning app for grad students at $12/month.')
  await page.getByRole('button', { name: 'Run focus group' }).click()
  await expect(page.getByRole('alert')).toHaveText('Attachment must be a PDF under 10 MB')
})

test('a visitor adds their own API key, and it is sent only where needed', async ({ page }) => {
  await serve(page, finished)
  const seen: Record<string, string | undefined> = {}
  page.on('request', r => { if (r.url().includes('/api/')) seen[`${r.method()} ${new URL(r.url()).pathname}`] = r.headers()['x-llm-key'] })
  await page.route('**/api/config', route => route.fulfill({ json: { needs_key: true } }))
  await page.route('**/api/key/check', route => route.request().headers()['x-llm-key'] === 'good-test-key'
    ? route.fulfill({ status: 204 }) : route.fulfill({ status: 400, json: { detail: "The provider didn't accept that key" } }))

  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Run focus group' })).toBeDisabled()
  await page.getByRole('link', { name: 'add your API key' }).click()
  await page.getByLabel('API key', { exact: true }).fill('wrong-test-key')
  await page.getByRole('button', { name: 'Check and save' }).click()
  await expect(page.getByRole('alert')).toContainText("didn't accept")
  await expect(page.getByLabel('AI provider').getByRole('option')).toHaveText(['Google Gemini', 'Groq (GPT and Qwen models)', 'ChatGPT (OpenAI)'])
  await page.getByLabel('API key', { exact: true }).fill(' "good-test-key" ')
  await page.getByRole('button', { name: 'Check and save' }).click()

  await page.getByPlaceholder(/What it is, who it.s for/).fill('An AI meal-planning app for grad students at $12/month.')
  await page.getByRole('button', { name: 'Run focus group' }).click()
  await expect(page).toHaveURL(/studies\/1$/)
  expect(seen['POST /api/studies']).toBe('good-test-key')
  expect(seen['GET /api/studies']).toBeUndefined()
  expect(seen['GET /api/studies/1/events']).toBeUndefined()
  expect(await page.evaluate(() => localStorage.getItem('model-key'))).toBeNull()  // not remembered unless asked

  await page.goto('/key')  // also works as a direct address, not only through the link
  await page.getByRole('button', { name: 'Remove key' }).click()
  expect(await page.evaluate(() => sessionStorage.getItem('model-key'))).toBeNull()
})
