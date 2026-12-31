/** 只写一个普通文件。时间固定为 DOS 纪元，同样的 HTML 在各机器得到相同的目录信息。 */
import assert from 'node:assert/strict'
import { crc32, deflateRawSync, inflateRawSync } from 'node:zlib'

export function singleZip(filename, content) {
  assert.match(filename, /^[\w.-]+\.html$/)
  const name = Buffer.from(filename)
  const plain = Buffer.from(content)
  const data = deflateRawSync(plain, { level: 9 })
  const short = n => { const b = Buffer.alloc(2); b.writeUInt16LE(n); return b }
  const word = n => { const b = Buffer.alloc(4); b.writeUInt32LE(n); return b }
  const fields = [
    short(20), short(0), short(8), short(0), short(33),
    word(crc32(plain)), word(data.length), word(plain.length), short(name.length), short(0),
  ]
  const header = Buffer.concat([word(0x04034b50), ...fields, name])
  const directory = Buffer.concat([
    word(0x02014b50), short(20), ...fields, short(0), short(0), short(0), word(0), word(0), name,
  ])
  const end = Buffer.concat([
    word(0x06054b50), short(0), short(0), short(1), short(1),
    word(directory.length), word(header.length + data.length), short(0),
  ])
  assert(inflateRawSync(data).equals(plain))
  return Buffer.concat([header, data, directory, end])
}
