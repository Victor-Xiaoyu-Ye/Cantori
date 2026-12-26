// Release tooling only. Verify the Windows manifest or both Mac inputs with the app's public key.
import CryptoKit
import Foundation

let args = CommandLine.arguments
guard [4, 7].contains(args.count), let raw = Data(base64Encoded: args[1]) else { exit(1) }
let key = try Curve25519.Signing.PublicKey(rawRepresentation: raw)
let feed = try Data(contentsOf: URL(fileURLWithPath: args[2]))
if args.count == 4 {
    guard let signature = Data(base64Encoded: args[3]),
          key.isValidSignature(signature, for: feed) else { exit(1) }
    exit(0)
}
guard let length = Int(args[3]), length > 0,
      let feedSignature = Data(base64Encoded: args[4]),
      let dmgSignature = Data(base64Encoded: args[6]) else { exit(1) }
let dmg = try Data(contentsOf: URL(fileURLWithPath: args[5]), options: .mappedIfSafe)
guard feed.count > length, key.isValidSignature(feedSignature, for: feed.prefix(length)),
      key.isValidSignature(dmgSignature, for: dmg) else {
    FileHandle.standardError.write(Data("Cantori update signature verification failed.\n".utf8))
    exit(1)
}
