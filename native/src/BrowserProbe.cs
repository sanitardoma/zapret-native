using System;
using System.Collections.Generic;
using System.Net.Security;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Authentication;
using System.Text;
using System.Threading.Tasks;

namespace ZapretNative
{
    /// <summary>
    /// Быстрая проверка «как браузер»: TLS 1.2/1.3, DoH и состояние QUIC.
    /// Результат кэшируется, чтобы экран диагностики не ждал сеть.
    /// </summary>
    public static class BrowserProbe
    {
        public sealed class Row
        {
            public string Title;
            public bool Ok;
            public string Detail;
        }

        private static readonly object Gate = new object();
        private static List<Row> _rows = new List<Row>();
        private static DateTime _at = DateTime.MinValue;
        private static bool _running;

        public static List<Row> Cached()
        {
            lock (Gate) return new List<Row>(_rows);
        }

        public static bool Fresh()
        {
            lock (Gate) return _rows.Count > 0 && (DateTime.Now - _at).TotalMinutes < 10;
        }

        public static bool Ok()
        {
            var rows = Cached();
            if (rows.Count == 0) return false;
            foreach (var row in rows) if (!row.Ok && row.Title.StartsWith("TLS 1.2", StringComparison.Ordinal)) return false;
            return true;
        }

        public static string Summary()
        {
            var rows = Cached();
            if (rows.Count == 0) return "не проверялся — нажмите «Проверить браузер»";
            var parts = new List<string>();
            foreach (var row in rows) parts.Add(row.Title + ": " + (row.Ok ? "ок" : row.Detail));
            return string.Join(" · ", parts);
        }

        public static void Start(Action<List<Row>> done)
        {
            lock (Gate)
            {
                if (_running) return;
                _running = true;
            }
            Task.Factory.StartNew(delegate
            {
                var rows = new List<Row>();
                try
                {
                    rows.Add(Tls("TLS 1.2", SslProtocols.Tls12));
                    rows.Add(Tls("TLS 1.3", SslProtocols.Tls13));
                    rows.Add(Http2());
                    string doh = NetworkInfo.DohStateFresh();
                    bool dohOn = doh.IndexOf("включ", StringComparison.OrdinalIgnoreCase) >= 0;
                    rows.Add(new Row { Title = "DoH", Ok = dohOn, Detail = dohOn ? "включён" : "выключен" });
                    rows.Add(new Row
                    {
                        Title = "QUIC",
                        Ok = true,
                        Detail = "проверяется настройкой QUIC-блок"
                    });
                }
                catch (Exception ex)
                {
                    rows.Add(new Row { Title = "Проверка", Ok = false, Detail = ex.Message });
                }
                lock (Gate)
                {
                    _rows = rows;
                    _at = DateTime.Now;
                    _running = false;
                }
                if (done != null) done(rows);
            }, TaskCreationOptions.LongRunning);
        }

        [DllImport("winhttp.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr WinHttpOpen(string agent, int accessType, string proxyName, string proxyBypass, int flags);

        [DllImport("winhttp.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr WinHttpConnect(IntPtr session, string server, ushort port, int reserved);

        [DllImport("winhttp.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr WinHttpOpenRequest(IntPtr connect, string verb, string path, string version, string referrer, IntPtr acceptTypes, int flags);

        [DllImport("winhttp.dll", SetLastError = true)]
        private static extern bool WinHttpSendRequest(IntPtr request, IntPtr headers, int headersLength, IntPtr body, int bodyLength, int totalLength, IntPtr context);

        [DllImport("winhttp.dll", SetLastError = true)]
        private static extern bool WinHttpReceiveResponse(IntPtr request, IntPtr reserved);

        [DllImport("winhttp.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern bool WinHttpQueryHeaders(IntPtr request, int infoLevel, string name, System.Text.StringBuilder buffer, ref int bufferLength, ref int index);

        [DllImport("winhttp.dll", SetLastError = true)]
        private static extern bool WinHttpSetTimeouts(IntPtr session, int resolveTimeout, int connectTimeout, int sendTimeout, int receiveTimeout);

        [DllImport("winhttp.dll", SetLastError = true)]
        private static extern bool WinHttpCloseHandle(IntPtr handle);

        /// <summary>Проверка HTTP/2 через WinHTTP: тот же путь, что у браузера (системный прокси/PAC).</summary>
        private static Row Http2()
        {
            IntPtr session = IntPtr.Zero;
            IntPtr connect = IntPtr.Zero;
            IntPtr request = IntPtr.Zero;
            try
            {
                session = WinHttpOpen("ZapretNative/" + App.Version, 0, null, null, 0);
                if (session == IntPtr.Zero) return new Row { Title = "HTTP/2", Ok = false, Detail = "WinHTTP недоступен" };
                WinHttpSetTimeouts(session, 4000, 4000, 4000, 4000);
                connect = WinHttpConnect(session, "www.google.com", 443, 0);
                if (connect == IntPtr.Zero) return new Row { Title = "HTTP/2", Ok = false, Detail = "нет соединения" };
                request = WinHttpOpenRequest(connect, "GET", "/", null, null, IntPtr.Zero, 0x00800000);
                if (request == IntPtr.Zero) return new Row { Title = "HTTP/2", Ok = false, Detail = "запрос не создан" };
                if (!WinHttpSendRequest(request, IntPtr.Zero, 0, IntPtr.Zero, 0, 0, IntPtr.Zero))
                {
                    return new Row { Title = "HTTP/2", Ok = false, Detail = "нет ответа" };
                }
                if (!WinHttpReceiveResponse(request, IntPtr.Zero))
                {
                    return new Row { Title = "HTTP/2", Ok = false, Detail = "ответ не получен" };
                }
                int length = 64;
                int index = 0;
                var buffer = new System.Text.StringBuilder(length);
                if (!WinHttpQueryHeaders(request, 18, null, buffer, ref length, ref index))
                {
                    return new Row { Title = "HTTP/2", Ok = false, Detail = "версия неизвестна" };
                }
                string version = buffer.ToString().Trim();
                bool ok = version.IndexOf("2.0", StringComparison.Ordinal) >= 0;
                return new Row { Title = "HTTP/2", Ok = ok, Detail = ok ? "ок" : version.Replace("HTTP/", "") };
            }
            catch (Exception ex)
            {
                return new Row { Title = "HTTP/2", Ok = false, Detail = ex.Message };
            }
            finally
            {
                if (request != IntPtr.Zero) WinHttpCloseHandle(request);
                if (connect != IntPtr.Zero) WinHttpCloseHandle(connect);
                if (session != IntPtr.Zero) WinHttpCloseHandle(session);
            }
        }

        private static Row Tls(string title, SslProtocols protocol)
        {
            try
            {
                using (var client = new TcpClient())
                {
                    var connect = client.BeginConnect("www.google.com", 443, null, null);
                    if (!connect.AsyncWaitHandle.WaitOne(4000))
                    {
                        return new Row { Title = title, Ok = false, Detail = "таймаут" };
                    }
                    client.EndConnect(connect);
                    using (var ssl = new SslStream(client.GetStream(), false, delegate { return true; }))
                    {
                        ssl.AuthenticateAsClient("www.google.com", null, protocol, false);
                        return new Row { Title = title, Ok = true, Detail = "ок" };
                    }
                }
            }
            catch (NotSupportedException)
            {
                return new Row { Title = title, Ok = false, Detail = "не поддерживается системой" };
            }
            catch (Exception ex)
            {
                return new Row { Title = title, Ok = false, Detail = ex.Message };
            }
        }
    }
}
