import type { Corpus, Hit, SearchMode } from '../types'

type Doc = Corpus['documents'][number]
type Weights = Map<string, number>
type Ranking = Map<number, number>
interface Chunk {
  doc: Doc
  paragraph: number
  chunkId: string
  text: string
  body: Set<string>
  counts: Weights
  aliases: Set<string>
  length: number
}

const normalize = (text: string) => text.normalize('NFKC').toLowerCase()

function frequencies(terms: Iterable<string>): Weights {
  const counts: Weights = new Map()
  for (const term of terms) counts.set(term, (counts.get(term) ?? 0) + 1)
  return counts
}

// 用补偿求和减少累加误差，避免 Python math.fsum 与浏览器在接近平局时换位。
function sum(values: Iterable<number>): number {
  let total = 0
  let correction = 0
  for (const value of values) {
    const next = total + value
    correction += total >= value ? total - next + value : value - next + total
    total = next
  }
  return total + correction
}

// 与 backend/rag/text.py 保持相同切片和编号。按码点计数，不把一个代理对分开。
function* splitParagraph(text: string) {
  const chars = Array.from(text)
  let start = 0
  while (start < chars.length) {
    let end = Math.min(start + 220, chars.length)
    if (end < chars.length) {
      for (let i = end - 1; i >= start + 110; i--) {
        if (/[。！？；!?]/.test(chars[i]) ||
            (chars[i] === '.' && i + 1 < end && /\s/.test(chars[i + 1]))) {
          end = i + 1
          break
        }
      }
    }
    const part = chars.slice(start, end).join('').trim()
    if (part) yield part
    if (end === chars.length) break
    start = end - 36
  }
}

const descending = (route: Ranking) => [...route.keys()].sort((a, b) => route.get(b)! - route.get(a)!)

/** 公开站点直接在浏览器检索语料。词表、停用词和同义词来自离线导出包。 */
export class BrowserIndex {
  private readonly chunks: Chunk[] = []
  private readonly words: Set<string>
  private readonly concepts: string[][]
  private readonly idf: Weights = new Map()
  private readonly vectorIdf: Weights = new Map()
  private readonly vectors: Weights[]
  private readonly avgLength: number

  constructor(corpus: Corpus) {
    this.words = new Set(corpus.stop_words)
    this.concepts = corpus.concepts
    for (const doc of corpus.documents) {
      const header = [doc.title, ...doc.keywords].join(' ')
      const headerTerms = new Set(this.tokenize(header))
      doc.paragraphs.forEach((paragraph, i) => {
        let part = 0
        for (const text of splitParagraph(paragraph)) {
          const counts = frequencies(this.tokenize(text))
          const body = new Set(counts.keys())
          // 标题与关键词每个词最多给 0.5 次词频，保留正文匹配的主导地位。
          for (const term of headerTerms) counts.set(term, (counts.get(term) ?? 0) + 0.5)
          const aliases = this.aliases(header + ' ' + text, counts)
          this.chunks.push({
            doc, paragraph: i + 1, chunkId: `${doc.id}:p${i + 1}:c${++part}`,
            text, body, counts, aliases, length: sum(counts.values()),
          })
        }
      })
    }
    const size = this.chunks.length
    this.avgLength = sum(this.chunks.map(c => c.length)) / Math.max(1, size) || 1
    const df = frequencies(this.chunks.flatMap(c => [...c.counts.keys(), ...c.aliases]))
    for (const [term, freq] of df) {
      if (!term.startsWith('~')) this.idf.set(term, Math.log(1 + (size - freq + 0.5) / (freq + 0.5)))
      this.vectorIdf.set(term, 1 + Math.log((size + 1) / (freq + 1)))
    }
    this.vectors = this.chunks.map(c => this.project(c.counts, c.aliases, true))
  }

  private tokenize(text: string) {
    const terms: string[] = []
    for (const word of normalize(text).match(/[一-鿿]+|[a-z0-9]+(?:\.[0-9]+)?/g) ?? []) {
      if (/[一-鿿]/.test(word[0])) {
        for (let i = 0; i + 1 < word.length; i++) terms.push(word.slice(i, i + 2))
      } else terms.push(word)
    }
    return terms.filter(term => !this.words.has(term))
  }

  private aliases(text: string, counts: Weights) {
    const value = normalize(text)
    const aliases = new Set<string>()
    for (const group of this.concepts) {
      if (group.some(term => /^[a-z0-9]+$/i.test(term) ? counts.has(term) : value.includes(term))) {
        aliases.add('~' + group[0])
      }
    }
    return aliases
  }

  private project(counts: Weights, aliases: Set<string>, isDocument = false): Weights {
    // 保留非零坐标。文档权重转为与 Python array('f') 一致的单精度，查询保留双精度。
    const weights: Weights = new Map()
    for (const [term, tf] of counts) {
      const idf = this.vectorIdf.get(term)
      if (idf) weights.set(term, Math.sqrt(tf) * idf)
    }
    for (const alias of aliases) {
      const idf = this.vectorIdf.get(alias)
      if (idf) weights.set(alias, 2 * idf)
    }
    const norm = Math.sqrt(sum([...weights.values()].map(w => w * w)))
    for (const [term, value] of weights) {
      weights.set(term, isDocument ? Math.fround(value / norm) : value / norm)
    }
    return weights
  }

  private bm25(chunk: Chunk, terms: string[]) {
    const k1 = 1.5, b = 0.75
    const penalty = k1 * (1 - b + b * chunk.length / this.avgLength)
    return sum(terms.map(term => {
      const tf = chunk.counts.get(term) ?? 0
      return (this.idf.get(term) ?? 0) * tf * (k1 + 1) / (tf + penalty)
    }))
  }

  private rerank(chunk: Chunk, query: string, terms: string[], rrf: number, vector: number) {
    const total = sum(terms.map(term => this.idf.get(term) ?? 0))
    const covered = sum(terms.map(term =>
      chunk.counts.has(term) ? this.idf.get(term)! * (chunk.body.has(term) ? 1 : 0.45) : 0))
    const coverage = total ? covered / total : 0
    const text = normalize(chunk.text)
    const exact = text.includes(query) || chunk.doc.keywords.some(keyword => {
      const key = normalize(keyword)
      return key && query.includes(key) && text.includes(key)
    })
    const relevance = 0.25 * rrf * 61 / 2 + 0.27 * vector + 0.35 * coverage + 0.13 * Number(exact)
    return relevance * (0.90 + 0.10 * chunk.doc.authority)
  }

  search(query: string, topK = 5, mode: SearchMode = 'hybrid'): Hit[] {
    query = normalize(query).trim()
    if (!query || topK <= 0) return []
    const counts = frequencies(this.tokenize(query))
    const terms = [...counts.keys()]
    const aliases = this.aliases(query, counts)
    const weights = [...this.project(counts, aliases)]
    const bm25: Ranking = new Map(), vector: Ranking = new Map()
    this.chunks.forEach((chunk, i) => {
      const entity = chunk.doc.keywords[0]
      if (chunk.doc.synthetic && (!entity || !query.includes(normalize(entity)))) return
      const sparse = this.bm25(chunk, terms)
      const cosine = sum(weights.map(([t, w]) => (this.vectors[i].get(t) ?? 0) * w))
      if (sparse) bm25.set(i, sparse)
      if (cosine) vector.set(i, Math.min(1, cosine))
    })
    // 排名从 1 开始。只累加实际出现的路数，同分按首次出现的顺序保留。
    const rrf: Ranking = new Map(), hybrid: Ranking = new Map()
    const ranks = new Map<number, Record<string, number>>()
    for (const [name, route] of Object.entries({ bm25, vector })) {
      descending(route).forEach((i, index) => {
        const rank = index + 1
        ranks.set(i, { ...ranks.get(i), [name]: rank })
        rrf.set(i, (rrf.get(i) ?? 0) + 1 / (60 + rank))
      })
    }
    if (mode === 'hybrid') {
      for (const [i, fusion] of rrf) {
        hybrid.set(i, this.rerank(this.chunks[i], query, terms, fusion, vector.get(i) ?? 0))
      }
    }
    const route = { bm25, vector, rrf, hybrid }[mode]
    return descending(route).slice(0, topK).map(i => {
      const { doc, text, chunkId, paragraph, counts, aliases: headerAliases } = this.chunks[i]
      const matched = [...terms.filter(t => counts.has(t)), ...[...aliases].filter(t => headerAliases.has(t))]
      return {
        chunk_id: chunkId, doc_id: doc.id, title: doc.title, topic: doc.topic,
        published_at: doc.published_at, authority: doc.authority, url: doc.url, source: doc.source,
        paragraph, text, synthetic: doc.synthetic,
        measurements: doc.measurements.filter(m => m.paragraph === paragraph).map(m => ({ ...m })),
        score: route.get(i)!, bm25: bm25.get(i) ?? 0, vector: vector.get(i) ?? 0,
        rrf: rrf.get(i)!, ranks: ranks.get(i)!, matched_terms: matched.sort(),
      }
    })
  }
}
