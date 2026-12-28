// title: Static search
// layer: frontend
// summary: Ranks the snapshot's nodes for a query exactly as the live API does (src/backend/showcase/_query.py `search`), so the static site and a served one show the same hits in the same order. tests/fixtures/showcase-search.json holds the cases both must pass.
import type { NodeDetail, SearchHit } from './api'

// The words and acronyms `_query.py` `_WORD_RE` and `_ACRONYM_RE` read. Python's
// letters, digits and \b are Unicode; JavaScript's \w and \b are not, so spelled out.
const WORD =
  /[\p{L}\p{Nl}\p{No}][\u0300-\u036f\u0591-\u05bd\u05bf-\u05c2\u064b-\u065f\u0900-\u0963\u0966-\u109f\p{L}\p{N}_]+/gu
const ACRONYM = /(?<![\p{L}\p{N}_])[A-Z][A-Z0-9]+(?![\p{L}\p{N}_])/gu

const tokens = (text: string): Set<string> =>
  new Set([...(text.match(ACRONYM) ?? []), ...(text.toLowerCase().match(WORD) ?? [])])

// Four places, a tie to the even digit, as Python's round().
function round4(value: number): number {
  const scaled = value * 1e4
  const down = Math.floor(scaled)
  const up = scaled - down > 0.5 || (scaled - down === 0.5 && down % 2 === 1)
  return (up ? down + 1 : down) / 1e4
}

export function rank(nodes: readonly NodeDetail[], q: string, limit: number): SearchHit[] {
  const wanted = [...tokens(q)]
  const hits: SearchHit[] = []
  for (const { node_id, kind, title, path, summary, tags } of nodes) {
    const held = new Set([
      ...tags.map((tag) => tag.toLowerCase()), ...tokens(title), ...tokens(summary),
    ])
    const matched = wanted.filter((word) => held.has(word)).length
    if (matched === 0) continue
    hits.push({ node: { node_id, kind, title, path, summary }, score: round4(matched / wanted.length) })
  }
  // By code unit, not localeCompare, whose order is the reader's locale's.
  hits.sort((a, b) => b.score - a.score || (a.node.node_id < b.node.node_id ? -1 : 1))
  return hits.slice(0, limit)
}
