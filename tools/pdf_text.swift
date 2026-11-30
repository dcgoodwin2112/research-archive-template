// Extract text from PDFs with PDFKit. Usage: swift tools/pdf_text.swift <list-file>
// Each line of the list file: <pdf path><TAB><output text path>. Writes an empty file when a PDF has no text layer.
import Foundation
import PDFKit

let list = try String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8)
for line in list.split(separator: "\n") {
    let parts = line.split(separator: "\t", maxSplits: 1).map(String.init)
    if parts.count != 2 { continue }
    var text = ""
    if let doc = PDFDocument(url: URL(fileURLWithPath: parts[0])) {
        var pages: [String] = []
        for i in 0..<doc.pageCount {
            pages.append(doc.page(at: i)?.string ?? "")
        }
        text = pages.joined(separator: "\u{0C}")   // form feed between pages, as pdftotext writes
    }
    try text.write(toFile: parts[1], atomically: true, encoding: .utf8)
}
