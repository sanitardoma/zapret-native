using System;
using System.Net;

namespace ZapretNative
{
    /// <summary>
    /// Профиль TLS. Провайдерский DPI режет TLS 1.3 ClientHello для Discord,
    /// поэтому по умолчанию используется 1.2 — как в прежней версии программы.
    /// </summary>
    public static class TlsSetup
    {
        private static readonly object Gate = new object();

        /// <summary>Текущий режим: "12", "13" или "auto".</summary>
        public static string Mode = "12";

        public static void Apply(string mode)
        {
            lock (Gate)
            {
                Mode = Normalize(mode);
                Set(ProtocolFor(Mode));
            }
        }

        /// <summary>Переключить протокол на второй (для режима «авто»).</summary>
        public static void SwitchTo(string mode)
        {
            lock (Gate)
            {
                Set(ProtocolFor(Normalize(mode)));
            }
        }

        public static string Normalize(string mode)
        {
            if (string.Equals(mode, "13", StringComparison.OrdinalIgnoreCase)) return "13";
            if (string.Equals(mode, "auto", StringComparison.OrdinalIgnoreCase)) return "auto";
            return "12";
        }

        public static string Title(string mode)
        {
            mode = Normalize(mode);
            if (mode == "13") return "TLS 1.3";
            if (mode == "auto") return "авто (1.2 → 1.3)";
            return "TLS 1.2";
        }

        private static SecurityProtocolType ProtocolFor(string mode)
        {
            if (mode == "13") return SecurityProtocolType.Tls13;
            if (mode == "auto") return SecurityProtocolType.Tls12;
            return SecurityProtocolType.Tls12;
        }

        private static void Set(SecurityProtocolType protocol)
        {
            try
            {
                ServicePointManager.SecurityProtocol = protocol;
            }
            catch
            {
                // на старых системах Tls13 может отсутствовать — остаёмся на 1.2
                try { ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12; }
                catch { }
            }
        }
    }
}
