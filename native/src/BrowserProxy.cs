using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace ZapretNative
{
    /// <summary>
    /// Браузерный VPN без драйвера: PAC-файл отправляет выбранные сайты в SOCKS5 INCY,
    /// остальной трафик идёт напрямую. Работает для Chrome/Edge/Firefox (системный прокси).
    /// </summary>
    public static class BrowserProxy
    {
        public const string ListName = "browser-vpn.txt";
        public const string PacName = "browser.pac";
        public const string ModeOff = "off";
        public const string ModeSelected = "selected";
        public const string ModeAll = "all";

        public static string ListPath(App app)
        {
            return Path.Combine(app.Store.DataDir, ListName);
        }

        public static string PacPath(App app)
        {
            return Path.Combine(app.Store.DataDir, PacName);
        }

        public static bool IsOn(App app)
        {
            return !string.IsNullOrEmpty(app.Cfg.BrowserVpnMode) && app.Cfg.BrowserVpnMode != ModeOff;
        }

        public static void EnsureList(App app)
        {
            try
            {
                var path = ListPath(app);
                if (File.Exists(path)) return;
                Directory.CreateDirectory(app.Store.DataDir);
                File.WriteAllText(path,
                    "# Сайты, которые идут через INCY (по одному в строке).\r\n" +
                    "# Пример:\r\nyoutube.com\r\ndiscord.com\r\n",
                    new UTF8Encoding(false));
            }
            catch
            {
            }
        }

        public static string[] ReadDomains(App app)
        {
            var result = new List<string>();
            try
            {
                var path = ListPath(app);
                if (!File.Exists(path)) return new string[0];
                foreach (var raw in File.ReadAllLines(path))
                {
                    var line = raw.Trim();
                    if (line.Length == 0 || line.StartsWith("#") || line.StartsWith("//")) continue;
                    line = line.TrimStart('.');
                    if (line.Length == 0 || line.IndexOf(' ') >= 0 || line.IndexOf('/') >= 0) continue;
                    if (!result.Contains(line)) result.Add(line);
                }
            }
            catch
            {
            }
            return result.ToArray();
        }

        public static bool Apply(App app, out string info)
        {
            info = "";
            try
            {
                if (!IsOn(app))
                {
                    Restore(app, out info);
                    return true;
                }
                if (string.IsNullOrEmpty(app.Cfg.BrowserVpnBackup))
                {
                    app.Cfg.BrowserVpnBackup = SystemProxy.Snapshot();
                }
                var domains = ReadDomains(app);
                var pac = BuildPac(domains, app.Cfg.BrowserVpnMode == ModeAll, app.Cfg.IncyPort);
                Directory.CreateDirectory(app.Store.DataDir);
                File.WriteAllText(PacPath(app), pac, new UTF8Encoding(false));
                string error;
                SystemProxy.ApplyPac(new Uri(PacPath(app)).AbsoluteUri, out error);
                if (!string.IsNullOrEmpty(error))
                {
                    info = "PAC не применён: " + error;
                    return false;
                }
                app.SaveNow();
                info = app.Cfg.BrowserVpnMode == ModeAll
                    ? "весь браузерный трафик идёт через INCY (SOCKS 127.0.0.1:" + app.Cfg.IncyPort + ")"
                    : "через INCY идут " + domains.Length + " домен(ов) из " + ListName;
                return true;
            }
            catch (Exception ex)
            {
                info = ex.Message;
                return false;
            }
        }

        public static void Restore(App app, out string info)
        {
            info = "браузерный VPN выключен";
            try
            {
                if (string.IsNullOrEmpty(app.Cfg.BrowserVpnBackup)) return;
                string error;
                SystemProxy.Restore(app.Cfg.BrowserVpnBackup, out error);
                if (!string.IsNullOrEmpty(error)) info += ": " + error;
                app.Cfg.BrowserVpnBackup = "";
                app.SaveNow();
            }
            catch (Exception ex)
            {
                info += ": " + ex.Message;
            }
        }

        public static string BuildPac(string[] domains, bool all, int port)
        {
            var builder = new StringBuilder();
            builder.AppendLine("// Zapret: браузерный VPN через INCY (SOCKS5).");
            builder.AppendLine("function FindProxyForURL(url, host) {");
            builder.AppendLine("  var proxy = \"SOCKS5 127.0.0.1:" + port + "; DIRECT\";");
            if (all)
            {
                builder.AppendLine("  return proxy;");
            }
            else
            {
                builder.AppendLine("  var list = [");
                for (int i = 0; i < domains.Length; i++)
                {
                    builder.Append("    \"");
                    builder.Append(domains[i].Replace("\\", "\\\\").Replace("\"", ""));
                    builder.Append("\"");
                    if (i < domains.Length - 1) builder.Append(",");
                    builder.AppendLine();
                }
                builder.AppendLine("  ];");
                builder.AppendLine("  for (var i = 0; i < list.length; i++) {");
                builder.AppendLine("    if (host === list[i] || dnsDomainIs(host, \".\" + list[i])) return proxy;");
                builder.AppendLine("  }");
                builder.AppendLine("  return \"DIRECT\";");
            }
            builder.AppendLine("}");
            return builder.ToString();
        }
    }
}
