import { readFileSync } from 'node:fs'

export function fixture<T>(name: string): T {
  const path = new URL('../public/demo/' + name + '.json', import.meta.url)
  return JSON.parse(readFileSync(path, 'utf8'))
}
