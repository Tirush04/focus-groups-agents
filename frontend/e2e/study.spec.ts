import { expect, test } from '@playwright/test'

const persona = (name: string, stance: string) => ({
  name, age: 27, occupation: 'PhD student', location: 'Boston', segment: 'budget', background: '',
  attitudes: '', buying_behavior: '', stance, speaking_style: '',
})
const events = [
  { type: 'status', status: 'running' },
  { type: 'spec', spec: { product_name: 'MealMate', summary: 'AI meal planner, $12/mo', target_audience: '', research_questions: [], segments: ['budget'] } },
  { type: 'personas', personas: [persona('Priya', 'skeptic'), persona('Marcus', 'supporter')] },
  { type: 'turn', round: 0, persona: null, kind: 'question', text: 'First reactions?' },
  { type: 'turn_start', round: 0, persona: 0 },
  { type: 'delta', persona: 0, text: '$12 is a lot ' },
  { type: 'turn', round: 0, persona: 0, kind: 'answer', text: '$12 is a lot on a stipend.' },
  { type: 'scores', scores: [{ persona: 0, purchase_intent: 2, willingness_to_pay: '$5', top_driver: '', top_objection: 'price', quote: '' },
                             { persona: 1, purchase_intent: 4, willingness_to_pay: '$12', top_driver: '', top_objection: '', quote: '' }] },
  { type: 'report', markdown: '## Executive summary\nPrice is the main barrier.' },
  { type: 'status', status: 'done' },
  { type: 'cost', usd: 0.84 },
  { type: 'end' },
]

test('brief → live discussion → report → interview', async ({ page }) => {
  await page.route('**/api/studies', route => route.request().method() === 'POST'
    ? route.fulfill({ status: 201, json: { id: 1 } })
    : route.fulfill({ json: [] }))
  await page.route('**/api/studies/1/events', route => route.fulfill({
    contentType: 'text/event-stream', body: events.map(e => `data: ${JSON.stringify(e)}\n\n`).join(''),
  }))
  await page.route('**/api/studies/1/personas/0/chat', route => route.fulfill({
    contentType: 'text/plain', body: 'Maybe at $6 with a student discount.',
  }))

  await page.goto('/')
  await page.getByPlaceholder(/Product, ad or idea/).fill('An AI meal-planning app for grad students at $12/month.')
  await page.getByRole('button', { name: 'Run focus group' }).click()

  await expect(page).toHaveURL(/\/studies\/1$/)
  await expect(page.getByRole('heading', { name: 'MealMate' })).toBeVisible()
  await expect(page.getByText('Priya, 27')).toBeVisible()
  await expect(page.getByText('$12 is a lot on a stipend.')).toBeVisible()
  await expect(page.getByText('Price is the main barrier.')).toBeVisible()
  await expect(page.getByTestId('status')).toHaveText('done · $0.84')
  await expect(page.locator('article img')).toHaveCount(0)  // model output can't load remote images

  await page.getByPlaceholder(/Ask Priya/).fill('What price would work?')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page.getByText('Maybe at $6 with a student discount.')).toBeVisible()
})

test('shows a validation error from the API', async ({ page }) => {
  await page.route('**/api/studies', route => route.request().method() === 'POST'
    ? route.fulfill({ status: 422, json: { detail: 'Attachment must be a PDF under 10 MB' } })
    : route.fulfill({ json: [] }))
  await page.goto('/')
  await page.getByPlaceholder(/Product, ad or idea/).fill('An AI meal-planning app for grad students at $12/month.')
  await page.getByRole('button', { name: 'Run focus group' }).click()
  await expect(page.getByRole('alert')).toHaveText('Attachment must be a PDF under 10 MB')
})
