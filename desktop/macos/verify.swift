// Release tooling only. Verify both inputs with the public key embedded in the app.
import CryptoKit
import Foundation

let args = CommandLine.arguments
guard args.count == 7, let raw = Data(base64Encoded: args[1]),
      let length = Int(args[3]), length > 0,
      let feedSignature = Data(base64Encoded: args[4]),
      let dmgSignature = Data(base64Encoded: args[6]) else { exit(1) }
let key = try Curve25519.Signing.PublicKey(rawRepresentation: raw)
let feed = try Data(contentsOf: URL(fileURLWithPath: args[2]))
let dmg = try Data(contentsOf: URL(fileURLWithPath: args[5]), options: .mappedIfSafe)
guard feed.count > length, key.isValidSignature(feedSignature, for: feed.prefix(length)),
      key.isValidSignature(dmgSignature, for: dmg) else {
    FileHandle.standardError.write(Data("Cantori update signature verification failed.\n".utf8))
    exit(1)
}
