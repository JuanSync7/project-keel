// title: Wiki response ordering tests
// layer: frontend
// summary: The wiki page ignores superseded successes and failures, including navigation history and searches invalidated during debounce.
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import ts from 'typescript'
import { describe, expect, it, vi } from 'vitest'
import type { DocGroup, NodeDetail, SearchHit } from './api'
import { requestSequence } from './requests'

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

function wiki(address = '') {
  const getNode = vi.fn<(id: string) => Promise<NodeDetail>>()
  const getTree = vi.fn<() => Promise<DocGroup[]>>()
  const search = vi.fn<(q: string, limit: number) => Promise<SearchHit[]>>()
  const renderNode = vi.fn()
  const mount = vi.fn()
  const showError = vi.fn()
  const pushState = vi.fn()
  const scrollIntoView = vi.fn()
  const inputHandlers: (() => void)[] = []
  const windowHandlers: Record<string, () => void> = {}
  const location = { search: address }
  const searchBox = {
    value: '',
    addEventListener: (_: string, handler: () => void) => inputHandlers.push(handler),
  }
  const page = readFileSync(new URL('../pages/wiki.astro', import.meta.url), 'utf8')
  // Compile the actual page handlers so missing guard wiring fails these tests.
  const script = page.split('<script>')[1]!.split('</script>')[0]!
    .replace(/^\s*import .*$/gm, '').split('// boot:')[0]!
  const code = ts.transpileModule(script, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
  }).outputText
  const handlers = runInNewContext(code + '\nrenderNode = render; ({ showNode, renderTree, runSearch })', {
    requestSequence, getNode, getTree, search, mount, showError, render: renderNode,
    byId: (id: string) => id === 'search' ? searchBox : { id, scrollIntoView },
    h: vi.fn(), nodeRefLink: vi.fn(), withBase: (url: string) => url,
    history: { pushState }, location, URLSearchParams,
    window: {
      addEventListener: (name: string, handler: () => void) => { windowHandlers[name] = handler },
    },
    clearTimeout: vi.fn(), setTimeout: vi.fn(),
  }) as {
    showNode: (id: string, push?: boolean) => Promise<void>
    renderTree: () => Promise<void>
    runSearch: (q: string) => Promise<void>
  }
  return {
    ...handlers, getNode, getTree, search, renderNode, mount, showError, pushState,
    scrollIntoView, type: () => inputHandlers[0]!(),
    back: (search: string) => { location.search = search; windowHandlers['popstate']!() },
  }
}

describe.each(['success', 'failure'])('superseded %s', (outcome) => {
  it('cannot change the node pane, history or scroll after a popstate navigation', async () => {
    const w = wiki(), old = deferred<NodeDetail>(), latest = deferred<NodeDetail>()
    w.getNode.mockReturnValueOnce(old.promise).mockReturnValueOnce(latest.promise)
    const a = w.showNode('old'), b = w.showNode('latest', false)
    const node = { node_id: 'latest' } as NodeDetail
    latest.resolve(node)
    await b
    if (outcome === 'success') old.resolve({ node_id: 'old' } as NodeDetail)
    else old.reject(new Error('old'))
    await a
    expect(w.renderNode.mock.calls).toEqual([[node]])
    expect(w.pushState).not.toHaveBeenCalled()
    expect(w.showError).not.toHaveBeenCalled()
    expect(w.scrollIntoView).toHaveBeenCalledTimes(1)
  })

  it.each(['new query', ''])('cannot replace the sidebar after searching %j', async (query) => {
    const w = wiki(), old = deferred<SearchHit[]>()
    w.search.mockReturnValueOnce(old.promise).mockResolvedValueOnce([])
    w.getTree.mockResolvedValue([])
    const a = w.runSearch('old')
    await w.runSearch(query)
    // Empty queries start renderTree without awaiting it in runSearch.
    await Promise.resolve()
    if (outcome === 'success') old.resolve([])
    else old.reject(new Error('old'))
    await a
    expect(w.mount).toHaveBeenCalledTimes(1)
    expect(w.showError).not.toHaveBeenCalled()
  })

  it('cannot replace search results with the initial tree', async () => {
    const w = wiki(), old = deferred<DocGroup[]>()
    w.getTree.mockReturnValueOnce(old.promise)
    w.search.mockResolvedValueOnce([])
    const a = w.renderTree()
    await w.runSearch('new')
    if (outcome === 'success') old.resolve([])
    else old.reject(new Error('old'))
    await a
    expect(w.mount).toHaveBeenCalledTimes(1)
    expect(w.showError).not.toHaveBeenCalled()
  })

  it('cannot update the sidebar during the next input debounce', async () => {
    const w = wiki(), old = deferred<SearchHit[]>()
    w.search.mockReturnValueOnce(old.promise)
    const a = w.runSearch('old')
    w.type()
    if (outcome === 'success') old.resolve([])
    else old.reject(new Error('old'))
    await a
    expect(w.mount).not.toHaveBeenCalled()
    expect(w.showError).not.toHaveBeenCalled()
  })
})

it('keeps node and sidebar requests independent and reports current errors', async () => {
  const w = wiki(), node = deferred<NodeDetail>()
  w.getNode.mockReturnValueOnce(node.promise)
  w.search.mockResolvedValueOnce([])
  const a = w.showNode('current')
  await w.runSearch('current')
  node.reject(new Error('current failure'))
  await a
  expect(w.showError).toHaveBeenCalledTimes(1)
  expect(w.mount).toHaveBeenCalledTimes(1)
})

it.each([['?id=older', 'older'], ['', 'conventions']])(
  'Back to %j shows that entry and drops the pending one', async (search, id) => {
    const w = wiki(), pending = deferred<NodeDetail>(), node = { node_id: id } as NodeDetail
    w.getNode.mockReturnValueOnce(pending.promise).mockResolvedValueOnce(node)
    const a = w.showNode('pending')
    w.back(search)
    await vi.waitFor(() => expect(w.renderNode).toHaveBeenCalledTimes(1))
    pending.resolve({ node_id: 'pending' } as NodeDetail)
    await a
    expect(w.getNode.mock.lastCall).toEqual([id])
    expect(w.renderNode.mock.calls).toEqual([[node]])
    expect(w.pushState).not.toHaveBeenCalled()
  })
