// title: Latest request guard
// layer: frontend
// summary: Give each request a predicate that becomes false as soon as the next request starts for the same view.

export function requestSequence(): () => () => boolean {
  let current = 0
  return () => {
    const request = ++current
    return () => request === current
  }
}
