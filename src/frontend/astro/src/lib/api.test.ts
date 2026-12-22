// title: Showcase API client tests
// layer: frontend
// summary: Live requests normalize the API base; failed snapshot loads can be retried and concurrent readers share a successful cache.
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { NodeDetail } from './api'

const node: NodeDetail = {
  node_id: 'guide', kind: 'doc', title: 'Guide', path: 'guide.md',
  summary: '', excerpt: '', owner: '', owner_source: null, tags: [],
  anchor: '', lineno: 0, parent: null, children: [], related: [], markdown: '',
}

async function staticAPI(): Promise<typeof import('./api')> {
  vi.stubEnv('PUBLIC_DATA_MODE', 'static')
  vi.stubEnv('BASE_URL', '/docs/')
  vi.resetModules()
  return import('./api')
}

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

it.each([
  [undefined, ''], ['', ''], ['/', ''],
  ['/gateway', '/gateway'], ['/gateway/', '/gateway'], ['/gateway////', '/gateway'],
])('joins the live API base %j without duplicate slashes', async (base, expected) => {
  vi.stubEnv('PUBLIC_API_BASE', base)
  vi.stubEnv('PUBLIC_DATA_MODE', 'live')
  vi.resetModules()
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json({}))
  vi.stubGlobal('fetch', fetcher)
  const api = await import('./api')

  await api.getOverview()
  await api.getFeatures()
  await api.getNode('guide / detail')
  await api.search('two words')
  expect(await api.ping()).toBe(true)
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    `${expected}/api/overview`, `${expected}/api/features`,
    `${expected}/api/wiki/node?id=guide%20%2F%20detail`,
    `${expected}/api/search?q=two%20words&limit=10`, `${expected}/health`,
  ])
})

describe.each(['network', 'http', 'json'])('a failed %s snapshot load', (failure) => {
  it.each(['browse', 'search'])('allows retry after %s fails first', async (first) => {
    const fetcher = vi.fn<typeof fetch>()
    if (failure === 'network') fetcher.mockRejectedValueOnce(new Error('offline'))
    else if (failure === 'http') fetcher.mockResolvedValueOnce(new Response('', { status: 503 }))
    else fetcher.mockResolvedValueOnce(new Response('{'))
    fetcher.mockResolvedValueOnce(Response.json({ guide: node }))
    vi.stubGlobal('fetch', fetcher)
    const api = await staticAPI()

    const pending = first === 'browse' ? api.getNode('guide') : api.search('guide')
    await expect(pending).rejects.toThrow()
    await (first === 'browse' ? api.search('guide') : api.getNode('guide'))
    expect(await api.getNode('guide')).toEqual(node)
    expect((await api.search('guide')).map((hit) => hit.node.node_id)).toEqual(['guide'])
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(fetcher).toHaveBeenLastCalledWith('/docs/api/wiki/nodes.json', {
      headers: { accept: 'application/json' },
    })
  })
})

it('shares an in-flight load and retains it after success or an unknown node', async () => {
  let resolve!: (response: Response) => void
  const pending = new Promise<Response>((done) => { resolve = done })
  const fetcher = vi.fn<typeof fetch>().mockReturnValueOnce(pending)
  vi.stubGlobal('fetch', fetcher)
  const api = await staticAPI()
  const browsing = api.getNode('guide')
  const searching = api.search('guide')
  expect(fetcher).toHaveBeenCalledTimes(1)
  resolve(Response.json({ guide: node }))
  expect(await browsing).toEqual(node)
  expect(await searching).toHaveLength(1)
  await expect(api.getNode('absent')).rejects.toThrow('unknown node')
  expect(await api.getNode('guide')).toEqual(node)
  expect(fetcher).toHaveBeenCalledTimes(1)
})

it('rejects concurrent readers together and shares their next attempt', async () => {
  const fetcher = vi.fn<typeof fetch>()
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce(Response.json({ guide: node }))
  vi.stubGlobal('fetch', fetcher)
  const api = await staticAPI()
  const failed = await Promise.allSettled([api.getNode('guide'), api.search('guide')])
  expect(failed.map((result) => result.status)).toEqual(['rejected', 'rejected'])
  expect(fetcher).toHaveBeenCalledTimes(1)
  const [detail, hits] = await Promise.all([api.getNode('guide'), api.search('guide')])
  expect(detail).toEqual(node)
  expect(hits).toHaveLength(1)
  expect(fetcher).toHaveBeenCalledTimes(2)
})
