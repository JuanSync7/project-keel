// title: Static wiki cache tests
// layer: frontend
// summary: Failed snapshot loads can be retried by browsing or search; concurrent readers share a fetch and successful data stays cached.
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
