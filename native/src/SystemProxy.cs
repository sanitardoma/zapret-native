using System;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Microsoft.Win32;

namespace ZapretNative
{
    /// <summary>
    /// Системный прокси WinINET: включение локального SOCKS и возврат прежних
    /// настроек. Нужен для программ, которые не умеют SOCKS сами.
    /// </summary>
    public static class SystemProxy
    {
        private const string KeyPath = @"Software\Microsoft\Windows\CurrentVersion\Internet Settings";
        private const int InternetOptionSettingsChanged = 39;
        private const int InternetOptionRefresh = 37;

        [DllImport("wininet.dll", SetLastError = true)]
        private static extern bool InternetSetOption(IntPtr internet, int option, IntPtr buffer, int length);

        /// <summary>Снимок текущих настроек в одну строку, чтобы потом вернуть как было.</summary>
        public static string Snapshot()
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(KeyPath, false))
                {
                    if (key == null) return "";
                    string server = Convert.ToString(key.GetValue("ProxyServer", ""));
                    string over = Convert.ToString(key.GetValue("ProxyOverride", ""));
                    string auto = Convert.ToString(key.GetValue("AutoConfigURL", ""));
                    int enable = 0;
                    try { enable = Convert.ToInt32(key.GetValue("ProxyEnable", 0)); } catch { }
                    return enable + "|" + server + "|" + over + "|" + auto;
                }
            }
            catch
            {
                return "";
            }
        }

        public static void ApplyProxy(bool enabled, string host, int port, out string error)
        {
            error = "";
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(KeyPath, true))
                {
                    if (key == null)
                    {
                        error = "Раздел реестра прокси недоступен";
                        return;
                    }
                    if (enabled)
                    {
                        key.SetValue("ProxyEnable", 1, RegistryValueKind.DWord);
                        key.SetValue("ProxyServer", "socks=" + host + ":" + port, RegistryValueKind.String);
                        key.SetValue("ProxyOverride", "<local>", RegistryValueKind.String);
                        // PAC-файл перебил бы ручные настройки — снимаем его на время.
                        DeleteValue(key, "AutoConfigURL");
                    }
                    Refresh();
                }
            }
            catch (Exception ex)
            {
                error = ex.Message;
            }
        }

        /// <summary>Вернуть настройки из снимка Snapshot().</summary>
        /// <summary>Включить PAC-файл (браузерный VPN): ручной прокси не трогаем, режим — автонастройка.</summary>
        public static void ApplyPac(string pacUrl, out string error)
        {
            error = "";
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(KeyPath, true))
                {
                    if (key == null)
                    {
                        error = "Раздел реестра прокси недоступен";
                        return;
                    }
                    key.SetValue("AutoConfigURL", pacUrl, RegistryValueKind.String);
                    key.SetValue("ProxyEnable", 0, RegistryValueKind.DWord);
                    Refresh();
                }
            }
            catch (Exception ex)
            {
                error = ex.Message;
            }
        }

        public static bool Restore(string snapshot, out string error)
        {
            error = "";
            if (string.IsNullOrEmpty(snapshot)) return false;
            var parts = snapshot.Split('|');
            if (parts.Length < 4) return false;
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(KeyPath, true))
                {
                    if (key == null) return false;
                    int enable;
                    int.TryParse(parts[0], out enable);
                    key.SetValue("ProxyEnable", enable, RegistryValueKind.DWord);
                    if (string.IsNullOrEmpty(parts[1])) DeleteValue(key, "ProxyServer");
                    else key.SetValue("ProxyServer", parts[1], RegistryValueKind.String);
                    if (string.IsNullOrEmpty(parts[2])) DeleteValue(key, "ProxyOverride");
                    else key.SetValue("ProxyOverride", parts[2], RegistryValueKind.String);
                    if (string.IsNullOrEmpty(parts[3])) DeleteValue(key, "AutoConfigURL");
                    else key.SetValue("AutoConfigURL", parts[3], RegistryValueKind.String);
                }
                Refresh();
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        private static void DeleteValue(RegistryKey key, string name)
        {
            try
            {
                if (key.GetValue(name) != null) key.DeleteValue(name, false);
            }
            catch
            {
            }
        }

        private static void Refresh()
        {
            try
            {
                InternetSetOption(IntPtr.Zero, InternetOptionSettingsChanged, IntPtr.Zero, 0);
                InternetSetOption(IntPtr.Zero, InternetOptionRefresh, IntPtr.Zero, 0);
            }
            catch
            {
            }
        }
    }

    /// <summary>
    /// Проверка маршрута через SOCKS5: подключиться к узлу через локальный
    /// прокси и пройти TLS-рукопожатие. Так видно, идёт ли трафик через VPN.
    /// </summary>
    public static class SocksProbe
    {
        /// <summary>Возвращает "ok" или короткую причину отказа.</summary>
        public static string Test(string proxyHost, int proxyPort, string host, int port, int timeoutMs)
        {
            try
            {
                var task = System.Threading.Tasks.Task.Factory.StartNew(
                    delegate { return TestCore(proxyHost, proxyPort, host, port, timeoutMs); },
                    System.Threading.Tasks.TaskCreationOptions.LongRunning);
                if (!task.Wait(timeoutMs + 2000)) return "таймаут";
                return task.Result;
            }
            catch (Exception ex)
            {
                var inner = ex;
                while (inner.InnerException != null) inner = inner.InnerException;
                return "сбой: " + Short(inner.Message);
            }
        }

        private static string TestCore(string proxyHost, int proxyPort, string host, int port, int timeoutMs)
        {
            try
            {
                using (var client = new TcpClient())
                {
                    var connect = client.ConnectAsync(proxyHost, proxyPort);
                    if (!connect.Wait(timeoutMs)) return "прокси не отвечает";
                    client.ReceiveTimeout = timeoutMs;
                    client.SendTimeout = timeoutMs;
                    var stream = client.GetStream();

                    // приветствие SOCKS5 без авторизации
                    stream.Write(new byte[] { 5, 1, 0 }, 0, 3);
                    var hello = ReadExactly(stream, 2);
                    if (hello == null || hello[0] != 5) return "не SOCKS5";
                    if (hello[1] != 0) return "требуется авторизация";

                    // CONNECT по имени хоста: DNS решает сам прокси
                    var name = Encoding.ASCII.GetBytes(host);
                    var request = new byte[7 + name.Length];
                    request[0] = 5;
                    request[1] = 1;
                    request[2] = 0;
                    request[3] = 3;
                    request[4] = (byte)name.Length;
                    Buffer.BlockCopy(name, 0, request, 5, name.Length);
                    request[5 + name.Length] = (byte)(port >> 8);
                    request[6 + name.Length] = (byte)(port & 0xFF);
                    stream.Write(request, 0, request.Length);

                    var reply = ReadExactly(stream, 4);
                    if (reply == null || reply[0] != 5) return "нет ответа SOCKS";
                    if (reply[1] != 0) return "прокси отказал (код " + reply[1] + ")";
                    int skip = reply[3] == 1 ? 4 : reply[3] == 4 ? 16 : reply[3] == 3 ? 1 + ReadExactly(stream, 1)[0] : 0;
                    if (ReadExactly(stream, skip + 2) == null) return "обрыв SOCKS";

                    using (var ssl = new SslStream(stream, false, delegate { return true; }))
                    {
                        ssl.AuthenticateAsClient(host);
                    }
                    return "ok";
                }
            }
            catch (Exception ex)
            {
                var inner = ex;
                while (inner.InnerException != null) inner = inner.InnerException;
                return Short(inner.Message);
            }
        }

        private static byte[] ReadExactly(NetworkStream stream, int count)
        {
            if (count <= 0) return new byte[0];
            var buffer = new byte[count];
            int read = 0;
            while (read < count)
            {
                int n = stream.Read(buffer, read, count - read);
                if (n <= 0) return null;
                read += n;
            }
            return buffer;
        }

        private static string Short(string text)
        {
            if (string.IsNullOrEmpty(text)) return "ошибка";
            if (text.IndexOf("TLS", StringComparison.OrdinalIgnoreCase) >= 0) return "TLS";
            if (text.Length > 70) text = text.Substring(0, 70);
            return text;
        }
    }
}
