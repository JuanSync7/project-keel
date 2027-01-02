// title: Architecture diagrams journey
// layer: frontend
// summary: Opens the built architecture page in a headless browser and sees both diagrams drawn as SVG.
//
// The unit tests replace the diagram library, so only this journey runs the
// real one. No backend runs: the /api-fed panels are not asserted.
import { expect, test } from '@playwright/test'
import astroConfig from '../astro.config.mjs'

const base = (astroConfig.base ?? '/').replace(/\/+$/, '')

for (const [id, label] of [
  ['diagram-flow', 'deterministic checks'],
  ['diagram-layers', 'composition root'],
] as const) {
  test(`${id} is drawn with its labels`, async ({ page }) => {
    await page.goto(`${base}/architecture`)
    const drawing = page.locator(`#${id} > svg`)
    await expect(drawing).toBeVisible()
    await expect(drawing).toContainText(label)
  })
}
