using System;
using System.Security.Cryptography;
using System.Text;

namespace ZapretNative
{
    /// <summary>
    /// Шифрование секретов (пароль LAN-прокси) средствами Windows DPAPI:
    /// config.json не хранит пароль открытым текстом.
    /// </summary>
    public static class Secrets
    {
        public static string Protect(string text)
        {
            if (string.IsNullOrEmpty(text)) return "";
            try
            {
                var data = Encoding.UTF8.GetBytes(text);
                var encrypted = ProtectedData.Protect(data, null, DataProtectionScope.CurrentUser);
                return Convert.ToBase64String(encrypted);
            }
            catch
            {
                return "";
            }
        }

        public static string Unprotect(string encoded)
        {
            if (string.IsNullOrEmpty(encoded)) return "";
            try
            {
                var data = Convert.FromBase64String(encoded);
                var decrypted = ProtectedData.Unprotect(data, null, DataProtectionScope.CurrentUser);
                return Encoding.UTF8.GetString(decrypted);
            }
            catch
            {
                return "";
            }
        }

        /// <summary>Случайный пароль для LAN-прокси (буквы и цифры, без похожих символов).</summary>
        public static string GeneratePassword(int length)
        {
            const string alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
            var random = RandomNumberGenerator.Create();
            var bytes = new byte[Math.Max(8, length)];
            random.GetBytes(bytes);
            var builder = new StringBuilder(bytes.Length);
            foreach (var value in bytes) builder.Append(alphabet[value % alphabet.Length]);
            return builder.ToString();
        }

        /// <summary>Сравнение без раннего выхода: не даёт угадывать пароль по времени ответа.</summary>
        public static bool FixedTimeEquals(string left, string right)
        {
            var a = Encoding.UTF8.GetBytes(left ?? "");
            var b = Encoding.UTF8.GetBytes(right ?? "");
            int diff = a.Length ^ b.Length;
            int count = Math.Max(a.Length, b.Length);
            for (int i = 0; i < count; i++)
            {
                int x = i < a.Length ? a[i] : 0;
                int y = i < b.Length ? b[i] : 0;
                diff |= x ^ y;
            }
            return diff == 0;
        }
    }
}
