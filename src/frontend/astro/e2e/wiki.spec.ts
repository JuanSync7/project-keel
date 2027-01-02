// title: Wiki entry journey
// layer: frontend
// summary: Opens a wiki entry whose Markdown carries hostile HTML and sees the text without the attack.
//
// The unit tests replace the sanitizer, so only this journey runs the real one
// over the real Markdown renderer. The answers of the API are written here.
import { expect, test } from '@playwright/test'
import astroConfig from '../astro.config.mjs'

const base = (astroConfig.base ?? '/').replace(/\/+$/, '')

const HOSTILE = [
  'Plain **bold** text.',
  '<script>window.attacked = "script"</script>',
  '<img src="data:," onerror="window.attacked = \'handler\'" alt="picture">',
  '[a link](javascript:window.attacked="link")',
].join('\n\n')

const ENTRY = {
  node_id: 'hostile', kind: 'doc', title: 'Hostile entry', path: 'docs/hostile.md',
  summary: '', excerpt: '', owner: '', owner_source: null, tags: [], anchor: '',
  lineno: 0, parent: null, children: [], related: [], markdown: HOSTILE,
}

test('hostile Markdown in an entry is shown without its script, handler or link target', async ({
  page,
}) => {
  // The .json paths are the snapshot a static build reads.
  await page.route(/\/api\/wiki\/tree(\.json)?$/, (route) => route.fulfill({ json: [] }))
  await page.route(/\/api\/wiki\/node\?/, (route) => route.fulfill({ json: ENTRY }))
  await page.route(/\/api\/wiki\/nodes\.json$/, (route) =>
    route.fulfill({ json: { [ENTRY.node_id]: ENTRY } }),
  )
  await page.goto(`${base}/wiki?id=hostile`)

  const body = page.locator('#content .prose')
  await expect(body.locator('strong')).toHaveText('bold')
  await expect(body.getByText('a link')).toBeVisible()
  await expect(body.locator('img')).toHaveAttribute('alt', 'picture')
  await expect(body.locator('script')).toHaveCount(0)
  await expect(body.locator('[onerror]')).toHaveCount(0)
  await expect(body.locator('[href^="javascript:"]')).toHaveCount(0)
  expect(await page.evaluate(() => 'attacked' in window)).toBe(false)
})
