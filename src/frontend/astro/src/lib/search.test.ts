// title: Static search tests
// layer: frontend
// summary: The static site's ranking gives the hits and order the live API gives, over the cases the backend's own test reads.
import { expect, it } from 'vitest'
import type { NodeDetail } from './api'
import shared from '../../../../../tests/fixtures/showcase-search.json'
import { rank } from './search'

const nodes = shared.nodes.map((node): NodeDetail => ({
  ...node, kind: 'doc', path: '', excerpt: '', owner: '', owner_source: null, anchor: '',
  lineno: 0, parent: null, children: [], related: [], markdown: '',
}))

it.each(shared.cases)('ranks "$query" as the live API does', ({ query, limit, hits }) => {
  expect(rank(nodes, query, limit).map((hit) => [hit.node.node_id, hit.score])).toEqual(hits)
})
