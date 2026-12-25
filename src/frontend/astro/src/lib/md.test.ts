// title: Markdown link base tests
// layer: frontend
// summary: A document link the API resolved to a wiki entry lands under the site base once, and every other link stays as authored.
import { afterEach, describe, expect, it, vi } from 'vitest'

// The sanitizer needs a browser DOM; the links are marked's output before it.
vi.mock('dompurify', () => ({ default: { sanitize: (html: string) => html } }))

afterEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

async function hrefs(base: string, md: string): Promise<string[]> {
  vi.stubEnv('BASE_URL', base)
  vi.resetModules()
  const { renderMarkdown } = await import('./md')
  return [...renderMarkdown(md).matchAll(/href="([^"]*)"/g)].map((match) => match[1]!)
}

describe('wiki links in a rendered document', () => {
  it.each([
    ['/', '/wiki?id=a#part'],
    ['/site', '/site/wiki?id=a#part'],
    ['/site/', '/site/wiki?id=a#part'],
  ])('at base %j lead to %j', async (base, expected) => {
    expect(await hrefs(base, '[x](/wiki?id=a#part) and [y]\n\n[y]: /wiki?id=a#part'))
      .toEqual([expected, expected])
  })

  it('keeps an exported, an external and a same-page link as they are', async () => {
    const links = ['/site/wiki?id=a', 'https://example.test/wiki?id=a', '#part', '../x.md']
    expect(await hrefs('/site', links.map((link) => `[x](${link})`).join(' '))).toEqual(links)
  })
})
