// Renders proposal.html to a Letter-size PDF with the Chromium that Playwright already installed.
// Usage (from the repo root): node docs/proposal/render.cjs
const path = require('path')
const { chromium } = require(path.join(__dirname, '../../frontend/node_modules/@playwright/test'))

;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage()
  await page.goto('file://' + path.join(__dirname, 'proposal.html'))
  const out = path.join(__dirname, 'AI_Solution_Proposal_Focus_Groups_Agents.pdf')
  await page.pdf({ path: out, format: 'Letter', preferCSSPageSize: true, printBackground: true })
  await browser.close()
  console.log('wrote', out)
})()
