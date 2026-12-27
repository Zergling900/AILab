import fs from 'node:fs'
import { Resvg } from '@resvg/resvg-js'
const folder = 'src-tauri/icons/'
const png = (w) =>
  new Resvg(fs.readFileSync(folder + 'mark.svg'), { fitTo: { mode: 'width', value: w } })
    .render()
    .asPng()
fs.writeFileSync(folder + 'icon.png', png(512))
const chunks = Object.entries({
  icp4: 16,
  icp5: 32,
  icp6: 64,
  ic07: 128,
  ic08: 256,
  ic09: 512,
  ic10: 1024,
  ic11: 32,
  ic12: 64,
  ic13: 256,
  ic14: 512,
}).map(([tag, w]) => {
  const body = png(w),
    header = Buffer.alloc(8)
  header.write(tag)
  header.writeUInt32BE(8 + body.length, 4)
  return Buffer.concat([header, body])
})
const file = Buffer.concat([Buffer.alloc(8), ...chunks])
file.write('icns')
file.writeUInt32BE(file.length, 4)
fs.writeFileSync(folder + 'icon.icns', file)

// A real multi-resolution ICO, including small tray and taskbar sizes.
const sizes = [16, 24, 32, 48, 64, 128, 256]
const header = Buffer.alloc(6 + 16 * sizes.length)
header.writeUInt16LE(1, 2)
header.writeUInt16LE(sizes.length, 4)
let offset = header.length
const images = sizes.map((w, index) => {
  const body = png(w)
  const i = 6 + 16 * index
  header[i] = header[i + 1] = w % 256
  header.writeUInt16LE(1, i + 4)
  header.writeUInt16LE(32, i + 6)
  header.writeUInt32LE(body.length, i + 8)
  header.writeUInt32LE(offset, i + 12)
  offset += body.length
  return body
})
fs.writeFileSync(folder + 'icon.ico', Buffer.concat([header, ...images]))
