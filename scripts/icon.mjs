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
