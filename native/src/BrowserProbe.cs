using System;
using System.Collections.Generic;
using System.Net.Security;
using System.Net.Sockets;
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
