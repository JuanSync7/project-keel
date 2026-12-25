// title: Project identity
// layer: frontend
// summary: The project's name as config/project.json states it, and the forms the page chrome shows.
//
// Read from the manifest at build time, as the REST API's title is, so renaming
// the project there renames the site. Import this from component frontmatter
// only: a client script that imported it would ship the whole manifest.
import manifest from '../../../../../config/project.json'

// A name is ASCII words separated by spaces, underscores or hyphens.
export function nameWords(name: string): string[] {
  return name.split(/[ _-]+/).filter(Boolean)
}

// The header mark: the first letters of the first two words.
export function monogram(name: string): string {
  return nameWords(name)
    .slice(0, 2)
    .map((word) => word.charAt(0).toLowerCase())
    .join('')
}

export function projectName(source: { readonly name?: unknown }): string {
  if (typeof source.name !== 'string' || nameWords(source.name).length === 0) {
    throw new Error('config/project.json: name must be a non-empty string; the site is titled from it')
  }
  return source.name
}

export const PROJECT_NAME: string = projectName(manifest)
