// title: Independent showcase feed tests
// layer: frontend
// summary: Actual page scripts render healthy home feeds and architecture diagrams when a sibling fails, with errors confined to the failed section.
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import ts from 'typescript'
import { describe, expect, it, vi } from 'vitest'

function page(name: string, context: Record<string, unknown>) {
  const elements = new Map<string, { id: string, textContent: string, innerHTML: string }>()
  const byId = (id: string) => {
    if (!elements.has(id)) elements.set(id, { id, textContent: 'Loading…', innerHTML: '' })
    return elements.get(id)!
  }
  const mount = vi.fn()
  const showError = vi.fn()
  const boots: Promise<void>[] = []
  const source = readFileSync(new URL(`../pages/${name}.astro`, import.meta.url), 'utf8')
  // Execute the page's actual boot calls so a missing handler invocation fails too.
  const script = source.split('<script>')[1]!.split('</script>')[0]!
    .replace(/^\s*import .*$/gm, '')
    .replace(/void (\w+)\(\)/g, 'boots.push($1())')
  const code = ts.transpileModule(script, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
  }).outputText
  runInNewContext(code, {
    byId, mount, showError, boots, h: vi.fn(), featureCard: vi.fn(),
    document: { querySelectorAll: () => [] }, ...context,
  })
  return { byId, mount, showError, done: Promise.all(boots) }
}

describe('home feeds', () => {
  it.each(['overview', 'features'])('confines a failed %s feed to its sections', async (failed) => {
    const error = new Error(`${failed} unavailable`)
    const getOverview = vi.fn().mockResolvedValue({
      tagline: 'A project', summary: 'Overview summary', stats: { docs: 3 },
      conventions: ['One rule'], layers: [], transports: [],
    })
    const getFeatures = vi.fn().mockResolvedValue([{ title: 'A feature' }])
    if (failed === 'overview') getOverview.mockRejectedValueOnce(error)
    else getFeatures.mockRejectedValueOnce(error)
    const p = page('index', { getOverview, getFeatures })
    await p.done

    const mounted = p.mount.mock.calls.map(([target]) => target.id)
    const errors = p.showError.mock.calls.map(([target, err]) => [target.id, err])
    if (failed === 'overview') {
      expect(mounted).toEqual(['features-preview'])
      expect(p.byId('all-features').textContent).toBe('All 1 features →')
      expect(errors).toEqual([
        ['conventions', error], ['layers', error], ['transports', error],
      ])
    } else {
      expect(mounted).toEqual(['conventions', 'layers', 'transports'])
      expect(p.byId('hero-tagline').textContent).toBe('A project')
      expect(p.byId('overview-summary').textContent).toBe('Overview summary')
      expect(errors).toEqual([['features-preview', error]])
    }
  })
})

describe('architecture diagrams', () => {
  it.each(['flow', 'layers'])('renders the sibling when %s fails', async (failed) => {
    const error = new Error(`${failed} unavailable`)
    const render = vi.fn().mockImplementation(async (id: string) => {
      if (id === failed) throw error
      return { svg: `<svg>${id}</svg>` }
    })
    const p = page('architecture', {
      mermaid: { initialize: vi.fn(), render },
      getModels: vi.fn().mockResolvedValue([]),
      getPractices: vi.fn().mockResolvedValue([]),
      getProfiles: vi.fn().mockResolvedValue([]),
      getFeatures: vi.fn().mockResolvedValue([]),
    })
    await p.done

    const healthy = failed === 'flow' ? 'layers' : 'flow'
    expect(p.byId(`diagram-${healthy}`).innerHTML).toBe(`<svg>${healthy}</svg>`)
    expect(p.showError.mock.calls).toEqual([[p.byId(`diagram-${failed}`), error]])
    expect(p.mount.mock.calls.map(([target]) => target.id)).toEqual([
      'model-adapters', 'practice-list', 'profile-list', 'arch-features',
    ])
  })
})
