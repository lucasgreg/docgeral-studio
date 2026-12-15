// Recorte local do assunto principal (pessoa, casa, carro) com o Vision do macOS: recorte <entrada> <saida.png>
import CoreImage
import Foundation
import Vision

let a = CommandLine.arguments
guard a.count == 3 else { exit(2) }
let handler = VNImageRequestHandler(url: URL(fileURLWithPath: a[1]))
let req = VNGenerateForegroundInstanceMaskRequest()
do {
    try handler.perform([req])
    guard let r = req.results?.first, !r.allInstances.isEmpty else { exit(3) }
    let buf = try r.generateMaskedImage(ofInstances: r.allInstances, from: handler, croppedToInstancesExtent: false)
    let img = CIImage(cvPixelBuffer: buf)
    let cs = CGColorSpace(name: CGColorSpace.sRGB)!
    try CIContext().writePNGRepresentation(of: img, to: URL(fileURLWithPath: a[2]), format: .RGBA8, colorSpace: cs)
} catch {
    exit(1)
}
