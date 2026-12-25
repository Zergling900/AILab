// PDFKit reads an in-memory copy. This helper never receives a file path or a URL.
import Foundation
import PDFKit

let raw = FileHandle.standardInput.readDataToEndOfFile()
guard let doc = PDFDocument(data: raw), !doc.isLocked else { exit(2) }
guard doc.pageCount <= 600 else { exit(3) }
var pages = [String]()
var bytes = 0
for i in 0..<doc.pageCount {
  autoreleasepool {
    let text = doc.page(at: i)?.string ?? ""
    bytes += text.utf8.count
    guard bytes <= 12_000_000 else { exit(3) }
    pages.append(text)
  }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(pages))
