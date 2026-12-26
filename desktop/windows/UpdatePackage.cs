using System;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Org.BouncyCastle.Crypto.Parameters;
using Org.BouncyCastle.Crypto.Signers;

internal sealed class UpdatePackage
{
    // Shared with desktop/sparkle.py. Never take the key or a URL from the feed.
    const string PublicKey = "hX9KlxFbXFQcEr/voL3Kw0xDN317Q4TD0MkLItxft6g=";
    public const string FileName = "Cantori-win-x64-setup.exe";
    public string Version { get; }
    public long Size { get; }
    public string Sha256 { get; }
    public string Url => $"https://github.com/Victor-Xiaoyu-Ye/Cantori/releases/download/v{Version}/{FileName}";

    UpdatePackage(string version, long size, string sha256)
    {
        Version = version;
        Size = size;
        Sha256 = sha256;
    }

    static System.Version ParseVersion(string value, bool installed)
    {
        if (!System.Version.TryParse(value, out var version) || version.ToString() != value ||
            version.Major > 65534 || version.Minor > 65534 || version.Build < 0 || version.Build > 65534 ||
            version.Revision > (installed ? 0 : -1))
            throw new InvalidDataException("Invalid Cantori version.");
        return new System.Version(version.Major, version.Minor, version.Build);
    }

    public static UpdatePackage Parse(byte[] signedFeed, string currentVersion)
    {
        // The signature covers the first line including its LF. Require canonical
        // Base64 and exactly one trailing LF, even though FromBase64String is lax.
        const int signatureChars = 88;
        if (signedFeed == null || signedFeed.Length > 256 || signedFeed.Length < signatureChars + 2)
            throw new InvalidDataException("Invalid update feed length.");
        int length = signedFeed.Length - signatureChars - 1;
        if (signedFeed[length - 1] != '\n' || signedFeed[signedFeed.Length - 1] != '\n')
            throw new InvalidDataException("Invalid update feed envelope.");
        string encoded = Encoding.ASCII.GetString(signedFeed, length, signatureChars);
        byte[] signature;
        try { signature = Convert.FromBase64String(encoded); }
        catch (FormatException e) { throw new InvalidDataException("Malformed update signature.", e); }
        if (signature.Length != 64 || Convert.ToBase64String(signature) != encoded)
            throw new InvalidDataException("Invalid update signature encoding.");

        var verifier = new Ed25519Signer();
        verifier.Init(false, new Ed25519PublicKeyParameters(Convert.FromBase64String(PublicKey), 0));
        verifier.BlockUpdate(signedFeed, 0, length);
        if (!verifier.VerifySignature(signature))
            throw new InvalidDataException("Update signature verification failed.");

        var fields = Regex.Match(Encoding.ASCII.GetString(signedFeed, 0, length),
            @"\ACantori win-x64 ([0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}) ([1-9][0-9]{0,8}) ([0-9a-f]{64})\n\z");
        if (!fields.Success)
            throw new InvalidDataException("Malformed update manifest.");
        string version = fields.Groups[1].Value;
        long size = long.Parse(fields.Groups[2].Value, CultureInfo.InvariantCulture);
        if (size > 512L * 1024 * 1024)
            throw new InvalidDataException("Installer exceeds the size limit.");
        if (ParseVersion(version, false) <= ParseVersion(currentVersion, true))
            return null;
        return new UpdatePackage(version, size, fields.Groups[3].Value);
    }

    public void Verify(Stream stream)
    {
        if (stream == null || !stream.CanRead)
            throw new InvalidDataException("Unreadable installer.");
        if (stream.CanSeek)
            stream.Position = 0;
        using (var hash = SHA256.Create())
        {
            var buffer = new byte[65536];
            long received = 0;
            int count;
            while ((count = stream.Read(buffer, 0, buffer.Length)) > 0)
            {
                received += count;
                if (received > Size)
                    throw new InvalidDataException("Installer exceeds signed size.");
                hash.TransformBlock(buffer, 0, count, buffer, 0);
            }
            hash.TransformFinalBlock(Array.Empty<byte>(), 0, 0);
            string actual = BitConverter.ToString(hash.Hash).Replace("-", "").ToLowerInvariant();
            if (received != Size || actual != Sha256)
                throw new InvalidDataException("Installer verification failed.");
        }
    }
}
