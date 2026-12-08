using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace ZapretNative
{
    /// <summary>Контрольные суммы скачанных файлов.</summary>
    public static class HashUtil
    {
        public static string Sha256File(string path)
        {
            using (var sha = SHA256.Create())
            using (var stream = File.OpenRead(path))
            {
                var hash = sha.ComputeHash(stream);
                var builder = new StringBuilder(hash.Length * 2);
                foreach (var value in hash) builder.Append(value.ToString("x2"));
                return builder.ToString();
            }
        }

        /// <summary>Пустой ожидаемый хеш считается «не проверять».</summary>
        public static bool Matches(string path, string expected)
        {
            if (string.IsNullOrEmpty(expected)) return true;
            try
            {
                var clean = expected.Trim();
                if (clean.StartsWith("sha256:", StringComparison.OrdinalIgnoreCase)) clean = clean.Substring(7);
                return string.Equals(Sha256File(path), clean, StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return false;
            }
        }
    }
}
