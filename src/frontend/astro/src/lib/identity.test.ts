// title: Project identity tests
// layer: frontend
// summary: The site's name is the manifest's, a missing one fails the build, and its short forms follow it.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { PROJECT_NAME, monogram, nameWords, projectName } from './identity'

describe('PROJECT_NAME', () => {
  it('is the name config/project.json states', () => {
    const text = readFileSync(new URL('../../../../../config/project.json', import.meta.url), 'utf-8')
    const manifest = JSON.parse(text) as { name: string }
    expect(PROJECT_NAME).toBe(manifest.name)
  })
})

describe('projectName', () => {
  it.each([{}, { name: '' }, { name: ' _-' }, { name: null }, { name: 7 }])('refuses %j', (source) => {
    expect(() => projectName(source)).toThrow('config/project.json: name')
  })
})

describe('the short forms', () => {
  it.each([
    ['acme_widgets', ['acme', 'widgets'], 'aw'],
    ['Acme Big-Widgets', ['Acme', 'Big', 'Widgets'], 'ab'],
    ['solo', ['solo'], 's'],
  ])('of %j', (name, words, mark) => {
    expect(nameWords(name)).toEqual(words)
    expect(monogram(name)).toBe(mark)
  })
})
