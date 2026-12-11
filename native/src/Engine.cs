using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;

namespace ZapretNative
{
    /// <summary>Проверки доступности целей: HTTP с классификацией причины отказа.</summary>
    public static class CheckEngine
    {
        static CheckEngine()
        {
            try { System.Net.ServicePointManager.SecurityProtocol = System.Net.SecurityProtocolType.Tls12; }
            catch { }
        }

        private static readonly HttpClient Client = CreateClient();

        /// <summary>Сброс пула соединений: вызывается после перезапуска zapret.</summary>
        public static void ResetPool()
        {
            try { Client.CancelPendingRequests(); } catch { }
        }

        /// <summary>Таймаут одной попытки и число попыток: задаются настройками.</summary>
        public static int TimeoutSeconds = 8;
        public static int Attempts = 2;

        private static HttpClient CreateClient()
        {
            var handler = new HttpClientHandler { AllowAutoRedirect = true, UseCookies = false };
            var client = new HttpClient(handler);
            client.Timeout = TimeSpan.FromSeconds(12);
            client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ZapretNative/" + App.Version);
            return client;
        }

        /// <summary>Цели из конфига плюс критичные узлы, без которых Discord выглядит рабочим, но не грузит картинки и голос.</summary>
        public static List<TargetDef> WithEssentials(List<TargetDef> targets)
        {
            var all = new List<TargetDef>();
            foreach (var target in targets)
            {
                if (target == null || string.IsNullOrEmpty(target.Url)) continue;
                all.Add(target);
            }
            var extras = new TargetDef[]
            {
                new TargetDef { Name = "Discord CDN", Url = "https://cdn.discordapp.com", Kind = "http" },
                new TargetDef { Name = "Discord Media", Url = "https://media.discordapp.net", Kind = "http" },
                new TargetDef { Name = "Discord Updates", Url = "https://updates.discord.com", Kind = "http" },
                new TargetDef { Name = "YouTube Images", Url = "https://i.ytimg.com", Kind = "http" },
                new TargetDef { Name = "Discord Voice (STUN)", Url = "stun.l.google.com:19302", Kind = "stun" },
                new TargetDef { Name = "QUIC Google", Url = "www.google.com:443", Kind = "quic" }
            };
            foreach (var extra in extras)
            {
                bool present = false;
                foreach (var target in all)
                {
                    if (target.Url != null && target.Url.IndexOf(extra.Url, StringComparison.OrdinalIgnoreCase) >= 0) { present = true; break; }
                }
                if (!present) all.Add(extra);
            }
            if (all.Count > 12) all = all.GetRange(0, 12);
            return all;
        }

        public static Task<List<CheckResult>> RunAsync(List<TargetDef> targets)
        {
            return RunAsync(targets, 8, CancellationToken.None);
        }

        public static Task<List<CheckResult>> RunAsync(List<TargetDef> targets, int timeoutSeconds)
        {
            return RunAsync(targets, timeoutSeconds, CancellationToken.None);
        }

        public static async Task<List<CheckResult>> RunAsync(List<TargetDef> targets, int timeoutSeconds, CancellationToken token)
        {
            var tasks = new List<Task<CheckResult>>();
            foreach (var target in targets)
            {
                if (target == null || string.IsNullOrEmpty(target.Url)) continue;
                tasks.Add(CheckWithRetries(target, timeoutSeconds, token));
            }
            var results = await Task.WhenAll(tasks).ConfigureAwait(false);
            return new List<CheckResult>(results);
        }

        /// <summary>Повтор проверки: одиночный сбой сети не должен портить оценку пресета.</summary>
        private static async Task<CheckResult> CheckWithRetries(TargetDef target, int timeoutSeconds, CancellationToken token)
        {
            CheckResult last = null;
            int attempts = Math.Max(1, Math.Min(5, Attempts));
            for (int i = 0; i < attempts; i++)
            {
                if (token.IsCancellationRequested) break;
                last = await CheckOne(target, timeoutSeconds, token).ConfigureAwait(false);
                if (last.Ok) return last;
                if (i + 1 < attempts) await Task.Delay(150, token).ConfigureAwait(false);
            }
            return last ?? new CheckResult { Name = target.Name, Url = target.Url, Cause = "таймаут", Ok = false };
        }

        private static async Task<CheckResult> CheckOne(TargetDef target, int timeoutSeconds, CancellationToken token)
        {
            string kind = target.Kind == null ? "http" : target.Kind.ToLowerInvariant();
            if (kind == "stun") return UdpStun(target);
            if (kind == "quic") return UdpQuic(target);
            var result = new CheckResult { Name = target.Name, Url = target.Url };
            var watch = Stopwatch.StartNew();
            try
            {
                using (var request = new HttpRequestMessage(HttpMethod.Get, target.Url))
                using (var linked = CancellationTokenSource.CreateLinkedTokenSource(token))
                {
                    linked.CancelAfter(TimeSpan.FromSeconds(timeoutSeconds));
                    // Как в старой версии: новое соединение на каждую проверку.
                    // Иначе после перезапуска пресета переиспользуется старое
                    // соединение из пула, и проверка врёт.
                    request.Headers.ConnectionClose = true;
                    using (var response = await Client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, linked.Token))
                    {
                        watch.Stop();
                        result.Ms = (int)watch.ElapsedMilliseconds;
                        // Ответ получен — значит DNS, TCP и TLS работают: обход
                        // действует. Код 4xx/5xx оставляем как пометку, но не
                        // считаем провалом проверки.
                        result.Ok = true;
                        if ((int)response.StatusCode >= 400)
                        {
                            result.Error = "HTTP " + (int)response.StatusCode;
                            result.Cause = "HTTP";
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                watch.Stop();
                result.Ms = (int)watch.ElapsedMilliseconds;
                result.Ok = false;
                result.Cause = Classify(ex);
                // У отменённого запроса текст исключения — «Задача отменена»:
                // пользователю он ничего не объясняет, достаточно причины.
                result.Error = result.Cause == "таймаут" ? "" : Message(ex);
            }
            return result;
        }

        private static string Message(Exception ex)
        {
            var inner = ex;
            while (inner.InnerException != null) inner = inner.InnerException;
            return inner.Message;
        }

        /// <summary>
        /// STUN-проба: голос Discord начинается с STUN-запроса, поэтому ответ
        /// сервера показывает, проходит ли UDP-канал.
        /// </summary>
        private static readonly string[] StunFallbacks = new string[]
        {
            "stun.l.google.com:19302",
            "stun1.l.google.com:19302",
            "stun.cloudflare.com:3478"
        };

        /// <summary>
        /// STUN-проба: голос Discord начинается с STUN-запроса. Пробуем несколько
        /// серверов подряд — один может быть недоступен при живом голосе.
        /// </summary>
        private static CheckResult UdpStun(TargetDef target)
        {
            var endpoints = new List<string>();
            if (!string.IsNullOrEmpty(target.Url)) endpoints.Add(target.Url);
            foreach (var endpoint in StunFallbacks) if (!endpoints.Contains(endpoint)) endpoints.Add(endpoint);
            CheckResult last = null;
            foreach (var endpoint in endpoints)
            {
                string host;
                int port;
                if (!ParseEndpoint(endpoint, 19302, out host, out port)) continue;
                last = UdpStunOne(target.Name, endpoint, host, port);
                if (last.Ok) return last;
            }
            return last ?? new CheckResult { Name = target.Name, Url = target.Url, Cause = "UDP", Error = "нет STUN-серверов" };
        }

        private static CheckResult UdpStunOne(string name, string endpointText, string host, int port)
        {
            var result = new CheckResult { Name = name, Url = endpointText };
            var watch = Stopwatch.StartNew();
            try
            {
                var addresses = Dns.GetHostAddresses(host);
                IPAddress address = null;
                foreach (var candidate in addresses) { if (candidate.AddressFamily == AddressFamily.InterNetwork) { address = candidate; break; } }
                if (address == null && addresses.Length > 0) address = addresses[0];
                if (address == null) { result.Cause = "DNS"; return result; }
                using (var udp = new UdpClient(address.AddressFamily))
                {
                    udp.Client.ReceiveTimeout = 3000;
                    var packet = new byte[20];
                    packet[0] = 0x00; packet[1] = 0x01;
                    packet[2] = 0x00; packet[3] = 0x00;
                    packet[4] = 0x21; packet[5] = 0x12; packet[6] = 0xA4; packet[7] = 0x42;
                    var random = new Random();
                    for (int i = 8; i < 20; i++) packet[i] = (byte)random.Next(256);
                    var endpoint = new IPEndPoint(address, port);
                    udp.Send(packet, packet.Length, endpoint);
                    IPEndPoint from = null;
                    var data = udp.Receive(ref from);
                    watch.Stop();
                    result.Ms = (int)watch.ElapsedMilliseconds;
                    result.Ok = data != null && data.Length >= 20 && data[0] == 0x01;
                    if (!result.Ok) { result.Cause = "UDP"; result.Error = "нет STUN-ответа"; }
                }
            }
            catch (SocketException ex)
            {
                watch.Stop();
                result.Ms = (int)watch.ElapsedMilliseconds;
                result.Cause = ex.SocketErrorCode == SocketError.TimedOut ? "таймаут" : "UDP";
                if (result.Cause != "таймаут") result.Error = ex.SocketErrorCode.ToString();
            }
            catch (Exception ex)
            {
                watch.Stop();
                result.Ms = (int)watch.ElapsedMilliseconds;
                result.Cause = "UDP";
                result.Error = Message(ex);
            }
            return result;
        }

        private static CheckResult UdpQuic(TargetDef target)
        {
            var result = new CheckResult { Name = target.Name, Url = target.Url };
            var watch = Stopwatch.StartNew();
            string host;
            int port;
            if (!ParseEndpoint(target.Url, 443, out host, out port))
            {
                result.Cause = "адрес";
                result.Error = "не разобран адрес";
                return result;
            }
            try
            {
                var addresses = Dns.GetHostAddresses(host);
                IPAddress address = null;
                foreach (var candidate in addresses) { if (candidate.AddressFamily == AddressFamily.InterNetwork) { address = candidate; break; } }
                if (address == null && addresses.Length > 0) address = addresses[0];
                if (address == null) { result.Cause = "DNS"; return result; }
                using (var udp = new UdpClient(address.AddressFamily))
                {
                    udp.Client.ReceiveTimeout = 3000;
                    var packet = new byte[1200];
                    var random = new Random();
                    random.NextBytes(packet);
                    packet[0] = 0xC0;                                   // long header + fixed bit
                    packet[1] = 0x0A; packet[2] = 0x0A; packet[3] = 0x0A; packet[4] = 0x0A; // неизвестная версия
                    packet[5] = 0x08;                                   // DCID length
                    packet[13] = 0x00;                                  // SCID length
                    var endpoint = new IPEndPoint(address, port);
                    udp.Send(packet, packet.Length, endpoint);
                    IPEndPoint from = null;
                    var data = udp.Receive(ref from);
                    watch.Stop();
                    result.Ms = (int)watch.ElapsedMilliseconds;
                    result.Ok = data != null && data.Length > 0;
                    if (!result.Ok) { result.Cause = "UDP"; result.Error = "нет ответа QUIC"; }
                }
            }
            catch (SocketException ex)
            {
                watch.Stop();
                result.Ms = (int)watch.ElapsedMilliseconds;
                result.Cause = ex.SocketErrorCode == SocketError.TimedOut ? "таймаут" : "UDP";
                if (result.Cause != "таймаут") result.Error = ex.SocketErrorCode.ToString();
            }
            catch (Exception ex)
            {
                watch.Stop();
                result.Ms = (int)watch.ElapsedMilliseconds;
                result.Cause = "UDP";
                result.Error = Message(ex);
            }
            return result;
        }

        private static bool ParseEndpoint(string url, int defaultPort, out string host, out int port)
        {
            host = url;
            port = defaultPort;
            if (string.IsNullOrEmpty(url)) return false;
            if (host.StartsWith("stun://", StringComparison.OrdinalIgnoreCase)) host = host.Substring(7);
            else if (host.StartsWith("quic://", StringComparison.OrdinalIgnoreCase)) host = host.Substring(7);
            int colon = host.LastIndexOf(':');
            if (colon > 0)
            {
                int parsed;
                if (int.TryParse(host.Substring(colon + 1), out parsed))
                {
                    port = parsed;
                    host = host.Substring(0, colon);
                }
            }
            return host.Length > 0;
        }

        /// <summary>Причина отказа: DNS, TCP, TLS, таймаут или HTTP.</summary>
        private static string Classify(Exception ex)
        {
            var current = ex;
            int depth = 0;
            while (current != null && depth < 8)
            {
                if (current is TaskCanceledException || current is OperationCanceledException) return "таймаут";
                if (current is AuthenticationException) return "TLS";
                var socket = current as SocketException;
                if (socket != null)
                {
                    if (socket.SocketErrorCode == SocketError.HostNotFound || socket.SocketErrorCode == SocketError.NoData) return "DNS";
                    if (socket.SocketErrorCode == SocketError.ConnectionReset) return "RST";
                    return "TCP";
                }
                var text = current.Message ?? string.Empty;
                if (text.IndexOf("TLS", StringComparison.OrdinalIgnoreCase) >= 0 || text.IndexOf("SSL", StringComparison.OrdinalIgnoreCase) >= 0 || text.IndexOf("сертификат", StringComparison.OrdinalIgnoreCase) >= 0) return "TLS";
                var web = current as WebException;
                if (web != null)
                {
                    switch (web.Status)
                    {
                        case WebExceptionStatus.NameResolutionFailure: return "DNS";
                        case WebExceptionStatus.ConnectFailure: return "TCP";
                        case WebExceptionStatus.TrustFailure: return "TLS";
                        case WebExceptionStatus.Timeout: return "таймаут";
                        default: return "сеть";
                    }
                }
                current = current.InnerException;
                depth++;
            }
            return "сеть";
        }
    }

    /// <summary>Результат замера: скорость и адрес, с которого она получена.</summary>
    public sealed class SpeedResult
    {
        public double Mbps;
        public string Url;
    }

    /// <summary>Замер скорости: скачать ограниченный объём и посчитать Мбит/с.</summary>
    public static class SpeedEngine
    {
        /// <summary>Основной адрес из настроек плюс запасные, если он недоступен.</summary>
        public static List<string> Urls(string primary)
        {
            var list = new List<string>();
            if (!string.IsNullOrEmpty(primary)) list.Add(primary);
            if (!list.Contains("https://speed.cloudflare.com/__down?bytes=8000000")) list.Add("https://speed.cloudflare.com/__down?bytes=8000000");
            if (!list.Contains("https://proof.ovh.net/files/10Mb.dat")) list.Add("https://proof.ovh.net/files/10Mb.dat");
            return list;
        }

        /// <summary>Пробует адреса по очереди и возвращает первый удачный замер.</summary>
        public static async Task<SpeedResult> MeasureAsync(IList<string> urls, int maxBytes, int budgetMs)
        {
            var best = new SpeedResult();
            if (urls == null) return best;
            foreach (var url in urls)
            {
                if (string.IsNullOrEmpty(url)) continue;
                double value = await MeasureOneAsync(url, maxBytes, budgetMs).ConfigureAwait(false);
                if (value > best.Mbps)
                {
                    best.Mbps = value;
                    best.Url = url;
                }
                if (best.Mbps > 0) break;
            }
            return best;
        }

        private static readonly HttpClient Client = CreateClient();

        /// <summary>Сброс пула соединений: вызывается после перезапуска zapret.</summary>
        public static void ResetPool()
        {
            try { Client.CancelPendingRequests(); } catch { }
        }

        /// <summary>Таймаут одной попытки и число попыток: задаются настройками.</summary>
        public static int TimeoutSeconds = 8;
        public static int Attempts = 2;

        private static HttpClient CreateClient()
        {
            var handler = new HttpClientHandler { AllowAutoRedirect = true, UseCookies = false };
            var client = new HttpClient(handler);
            client.Timeout = TimeSpan.FromMinutes(3);
            client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ZapretNative/" + App.Version);
            return client;
        }

        /// <summary>
        /// @param url - адрес, отдающий поток данных (например, speed.cloudflare.com).
        /// @param maxBytes - предел загрузки, чтобы не тянуть весь файл.
        /// @param budgetMs - бюджет времени на замер.
        /// @returns Мбит/с или 0, если замер не удался (меньше 128 КБ данных).
        /// </summary>
        public static Task<double> MeasureAsync(string url, int maxBytes, int budgetMs)
        {
            return MeasureOneAsync(url, maxBytes, budgetMs);
        }

        private static async Task<double> MeasureOneAsync(string url, int maxBytes, int budgetMs)
        {
            if (string.IsNullOrEmpty(url)) return 0;
            long read = 0;
            var watch = Stopwatch.StartNew();
            try
            {
                using (var cts = new CancellationTokenSource(budgetMs))
                using (var request = new HttpRequestMessage(HttpMethod.Get, url))
                using (var response = await Client.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cts.Token))
                {
                    if (!response.IsSuccessStatusCode) return 0;
                    using (var stream = await response.Content.ReadAsStreamAsync())
                    {
                        var buffer = new byte[64 * 1024];
                        while (read < maxBytes)
                        {
                            int count;
                            try
                            {
                                count = await stream.ReadAsync(buffer, 0, buffer.Length, cts.Token);
                            }
                            catch (OperationCanceledException)
                            {
                                break;
                            }
                            catch (IOException)
                            {
                                break;
                            }
                            if (count <= 0) break;
                            read += count;
                            if (watch.ElapsedMilliseconds >= budgetMs) break;
                        }
                    }
                }
            }
            catch
            {
            }
            watch.Stop();
            if (read < 128 * 1024) return 0;
            double seconds = Math.Max(0.05, watch.Elapsed.TotalSeconds);
            return read * 8.0 / 1000000.0 / seconds;
        }
    }

    /// <summary>INCY (или другой локальный клиент) как VPN: запуск, остановка, проверка порта.</summary>
    public sealed class IncyEngine
    {
        private readonly AppConfig _cfg;
        private readonly Journal _log;
        private bool _statusCache;
        private DateTime _statusAt = DateTime.MinValue;

        public IncyEngine(AppConfig cfg, Journal log)
        {
            _cfg = cfg;
            _log = log;
        }

        public string Exe
        {
            get { return _cfg.IncyExe == null ? "" : _cfg.IncyExe; }
        }

        public int Port
        {
            get { return _cfg.IncyPort <= 0 ? 10808 : _cfg.IncyPort; }
        }

        public bool Installed
        {
            get { return Exe.Length > 0 && File.Exists(Exe); }
        }

        public bool Running
        {
            get
            {
                RefreshStatus();
                return _statusCache;
            }
        }

        /// <summary>Порт слушает и клиент запущен — с кэшем на две секунды.</summary>
        public bool PortOpen()
        {
            RefreshStatus();
            return _statusCache;
        }

        /// <summary>Сбросить кэш после запуска или остановки VPN.</summary>
        public void InvalidateStatus()
        {
            _statusAt = DateTime.MinValue;
        }

        private void RefreshStatus()
        {
            var now = DateTime.UtcNow;
            if ((now - _statusAt).TotalMilliseconds < 4000) return;
            var own = OwnProcesses();
            _statusCache = ProbePort() || own.Count > 0;
            foreach (var process in own)
            {
                try { process.Dispose(); } catch { }
            }
            _statusAt = now;
        }

        private bool ProbePort()
        {
            try
            {
                using (var client = new TcpClient())
                {
                    var task = client.ConnectAsync("127.0.0.1", Port);
                    if (!task.Wait(400)) return false;
                    return client.Connected;
                }
            }
            catch
            {
                return false;
            }
        }

        private List<Process> OwnProcesses()
        {
            var result = new List<Process>();
            string root = "";
            try
            {
                if (Exe.Length > 0) root = Path.GetDirectoryName(Path.GetFullPath(Exe)).TrimEnd('\\') + "\\";
            }
            catch
            {
            }
            // Без настроенного пути нельзя отличить свой VPN от чужого клиента:
            // раньше пустой путь совпадал с любым процессом xray/clash.
            if (root.Length == 0) return result;
            foreach (var name in new string[] { "incy", "xray", "sing-box", "mihomo", "clash", "v2ray" })
            {
                Process[] found;
                try { found = Process.GetProcessesByName(name); }
                catch { continue; }
                foreach (var process in found)
                {
                    bool own = root.Length == 0;
                    try
                    {
                        var path = process.MainModule.FileName;
                        own = path != null && Path.GetFullPath(path).StartsWith(root, StringComparison.OrdinalIgnoreCase);
                    }
                    catch
                    {
                    }
                    if (own) result.Add(process);
                    else { try { process.Dispose(); } catch { } }
                }
            }
            return result;
        }

        public Task<bool> StartAsync()
        {
            return Task.Factory.StartNew(delegate
            {
                if (!Installed)
                {
                    _log.Error("INCY не найден: " + Exe);
                    return false;
                }
                if (ProbePort())
                {
                    _log.Info("VPN уже слушает 127.0.0.1:" + Port);
                    InvalidateStatus();
                    return true;
                }
                try
                {
                    var info = new ProcessStartInfo { FileName = Exe, WorkingDirectory = Path.GetDirectoryName(Exe), UseShellExecute = true };
                    Process.Start(info);
                }
                catch (Exception ex)
                {
                    _log.Error("Не удалось запустить INCY: " + ex.Message);
                    return false;
                }
                for (int i = 0; i < 120; i++)
                {
                    Thread.Sleep(500);
                    if (ProbePort())
                    {
                        _log.Info("VPN подключён: SOCKS5 127.0.0.1:" + Port);
                        InvalidateStatus();
                        return true;
                    }
                }
                _log.Error("INCY не открыл порт " + Port + " за 60 секунд");
                return false;
            });
        }

        public void Stop()
        {
            foreach (var process in OwnProcesses())
            {
                try { process.Kill(); process.WaitForExit(2000); }
                catch { }
            }
            InvalidateStatus();
            _log.Info("VPN отключён");
        }
    }


    /// <summary>Общее состояние приложения: настройки, журнал, движки.</summary>
    public sealed class App
    {
        public const string Version = "3.13.7";

        /// <summary>Счётчик перезапусков обхода за сеанс (для истории здоровья).</summary>
        public int Restarts
        {
            get { return _restarts; }
        }

        public readonly AppConfig Cfg;
        public readonly ConfigStore Store;
        public readonly Journal Log;
        public readonly ZapretEngine Zapret;
        public readonly PresetScanner Scanner;
        public readonly IncyEngine Incy;
        public readonly TgBridge Tg;
        public readonly bool Elevated;
        public readonly bool SafeMode;
        public MainWindow Window;

        private int _restarts;
        private DateTime _lastRestartAt = DateTime.MinValue;
        private DateTime _lastWatchError = DateTime.MinValue;
        private volatile bool _starting;
        private DateTime _lastSpeedAt = DateTime.MinValue;
        private volatile bool _speedTesting;
        private DateTime _speedDropAt = DateTime.MinValue;
        private string _lastNetwork = "";
        private DateTime _lastNetworkAt = DateTime.MinValue;
        private DateTime _scheduleOnDate = DateTime.MinValue;
        private DateTime _scheduleOffDate = DateTime.MinValue;
        private DateTime _zapretCheckAt = DateTime.MinValue;
        private DateTime _verifyAt = DateTime.MinValue;
        private bool _verifiedCurrent;
        private DateTime _tgCheckAt = DateTime.MinValue;
        private int _tgRestarts;
        private DateTime _hourCheckAt = DateTime.MinValue;
        private DateTime _antiCheckAt = DateTime.MinValue;
        private bool _antiPaused;
        private bool? _scheduleState;
        private volatile bool _configLocked;
        private readonly object _saveGate = new object();
        private DateTime _lastSaveAt = DateTime.MinValue;
        private bool _savePending;
        private System.Threading.Timer _saveTimer;
        private DateTime _healthAt = DateTime.MinValue;
        private DateTime _resumeAt = DateTime.MinValue;
        public readonly LanProxy Lan;

        public App(ConfigStore store, bool elevated, bool safeMode)
        {
            Store = store;
            Elevated = elevated;
            SafeMode = safeMode;
            Cfg = store.Load();
            CheckEngine.TimeoutSeconds = Cfg.CheckTimeoutSeconds;
            CheckEngine.Attempts = Cfg.CheckAttempts;
            Log = new Journal(store.LogPath);
            Zapret = new ZapretEngine(Cfg, Log);
            Scanner = new PresetScanner(Cfg, Zapret, Log);
            Incy = new IncyEngine(Cfg, Log);
            Tg = new TgBridge(Cfg, Log, Save);
            if (Cfg.Presets.Count == 0)
            {
                var scanned = Zapret.ScanPresets();
                if (scanned.Count > 0) Cfg.Presets.AddRange(scanned);
            }
            if (string.IsNullOrEmpty(Cfg.Preset) && Cfg.Presets.Count > 0)
            {
                Cfg.Preset = Cfg.Presets.Contains("general.bat") ? "general.bat" : Cfg.Presets[0];
            }
            Save();
            Loc.Set(Cfg.Lang);
            TlsSetup.Apply(Cfg.TlsMode);
            Lan = new LanProxy(Cfg, Log);
            if (!SafeMode) ApplySystemTweaks();
            if (!SafeMode && Cfg.LanProxyEnabled)
            {
                Lan.EnsurePassword();
                string lanError;
                if (!Lan.Start(out lanError))
                {
                    Cfg.LanProxyEnabled = false;
                    Save();
                }
            }
            if (!SafeMode && Cfg.TgAutoStart && Tg.Configured && !Tg.Running)
            {
                Task.Factory.StartNew(delegate
                {
                    string tgError;
                    if (!Tg.Start(out tgError)) Log.Warn("tg-ws-proxy не запущен: " + tgError);
                }, TaskScheduler.Default);
            }
            NetworkInfo.PrimeDoh();
            NetworkInfo.PrimeFingerprint();
            BlackBox.Bind(Store.DataDir, delegate { return DescribeState(); });
            BlackBox.Attach(Log);
            ConfigHistory.Capture(Store.ConfigPath, Store.DataDir);
            if (!ConfigStore.IsSafePath(Cfg.ZapretDir)) Log.Warn("Путь к zapret содержит недопустимые символы — запуск пресетов заблокирован");
            if (!ConfigStore.IsSafePath(Cfg.IncyExe)) Log.Warn("Путь к INCY содержит недопустимые символы");
            if (!SafeMode && Cfg.CheckZapretUpdates) Task.Factory.StartNew(delegate { CheckZapretVersion(); }, TaskScheduler.Default);
            if (!SafeMode) Task.Factory.StartNew(delegate { NetworkInfo.Prime(); }, TaskScheduler.Default);
            if (Zapret.Running)
            {
                OrphanOnStart = true;
                Log.Info("Найден уже запущенный обход DPI из папки zapret — подхватываю (PID " + Zapret.Pid + ")");
            }
            if (SafeMode) Log.Warn("Безопасный режим: обход, VPN и прокси не запускаются");
        }

        /// <summary>При старте обнаружен уже работавший обход (например, программа была убита).</summary>
        public bool OrphanOnStart { get; private set; }

        /// <summary>Идёт запуск пресета в фоне.</summary>
        public bool Starting
        {
            get { return _starting; }
        }

        /// <summary>Последнее сохранение конфига не удалось.</summary>
        public bool SaveFailed { get; private set; }

        /// <summary>
        /// Приведение системы к состоянию старой версии: домены в списках zapret и,
        /// если включено, блокировка QUIC правилами брандмауэра.
        /// </summary>
        private void ApplySystemTweaks()
        {
            try
            {
                if (Zapret.Installed)
                {
                    int added = ZapretLists.EnsureDomains(Cfg, Log);
                    if (added > 0) Log.Info("Списки zapret дополнены доменами YouTube/Discord: " + added);
                }
                if (Cfg.Quic && Elevated)
                {
                    QuicBlock.Apply(true, Cfg.QuicDiscord, Log);
                }
                else if (!Cfg.Quic && Elevated)
                {
                    QuicBlock.Remove(Log);
                }
            }
            catch (Exception ex)
            {
                Log.Warn("Не удалось применить системные настройки: " + ex.Message);
            }
        }

        /// <summary>Включить или выключить блокировку QUIC (переключатель в настройках).</summary>
        public void SetQuicBlock(bool enabled)
        {
            if (SafeMode)
            {
                Log.Warn("Безопасный режим: правила QUIC не меняются");
                return;
            }
            Cfg.Quic = enabled;
            Save();
            if (enabled && !Elevated)
            {
                Log.Warn("QUIC-блок требует прав администратора");
                return;
            }
            if (enabled)
            {
                int rules = QuicBlock.Apply(true, Cfg.QuicDiscord, Log);
                Log.Info("QUIC-блок: правил " + rules + (rules == 0 ? " (браузеры не найдены)" : ""));
            }
            else
            {
                QuicBlock.Remove(Log);
                Log.Info("QUIC для браузеров разрешён");
            }
        }

        /// <summary>Сброс RTC/QUIC-сессий Discord: после смены пресета клиент часто «залипает».</summary>
        public void RestartDiscord()
        {
            Task.Factory.StartNew(delegate { DiscordClient.Restart(Log); }, TaskScheduler.Default);
        }

        /// <summary>Снять снимок здоровья за сутки (не чаще раза в 10 минут).</summary>
        private void RecordHealth()
        {
            if ((DateTime.Now - _healthAt).TotalMinutes < 10) return;
            _healthAt = DateTime.Now;
            HealthHistory.Record(this);
        }

        /// <summary>Система проснулась: обновить сеть, DoH и при необходимости поднять обход.</summary>
        public void OnPowerResume()
        {
            if ((DateTime.Now - _resumeAt).TotalSeconds < 3) return;
            _resumeAt = DateTime.Now;
            Log.Info("Система проснулась: обновляю сеть и обход");
            _lastNetworkAt = DateTime.MinValue;
            _zapretCheckAt = DateTime.MinValue;
            NetworkInfo.Prime();
            NetworkInfo.PrimeDoh();
            string preset = string.IsNullOrEmpty(Cfg.Preset) ? Zapret.PresetForScenario(Cfg.Scenario) : Cfg.Preset;
            if (Cfg.StartBypass && Elevated && !Zapret.Running && !string.IsNullOrEmpty(preset))
            {
                StartPresetAsync(preset);
            }
            if (Cfg.SystemProxy && Incy.Running)
            {
                string error;
                SystemProxy.ApplyProxy(true, "127.0.0.1", Cfg.IncyPort, out error);
            }
            if (BrowserProxy.IsOn(this))
            {
                string info;
                BrowserProxy.Apply(this, out info);
            }
            SaveNow();
        }

        /// <summary>Сменилась сеть: сбросить кэш имени и опросить заново.</summary>
        public void OnNetworkChanged()
        {
            _lastNetworkAt = DateTime.MinValue;
            NetworkInfo.Prime();
        }

        /// <summary>Сохранить настройки: быстрые подряд изменения склеиваются в одну запись.</summary>
        public void Save()
        {
            if (_configLocked) return;
            if ((DateTime.Now - _lastSaveAt).TotalMilliseconds >= 250)
            {
                SaveNow();
                return;
            }
            ScheduleSave();
        }

        private void ScheduleSave()
        {
            lock (_saveGate)
            {
                _savePending = true;
                if (_saveTimer == null)
                {
                    _saveTimer = new System.Threading.Timer(delegate { FlushSave(); }, null, 250,
                        System.Threading.Timeout.Infinite);
                }
                else
                {
                    _saveTimer.Change(250, System.Threading.Timeout.Infinite);
                }
            }
        }

        private void FlushSave()
        {
            lock (_saveGate)
            {
                if (!_savePending) return;
                _savePending = false;
            }
            SaveNow();
        }

        /// <summary>Записать настройки немедленно (выход, перезапуск, критичные действия).</summary>
        public void SaveNow()
        {
            if (_configLocked) return;
            _lastSaveAt = DateTime.Now;
            try
            {
                SaveFailed = !Store.Save(Cfg);
                if (!SaveFailed) ConfigHistory.Capture(Store.ConfigPath, Store.DataDir);
                if (SaveFailed) Log.Warn("Не удалось сохранить настройки: config.json занят или диск недоступен");
            }
            catch (Exception ex)
            {
                SaveFailed = true;
                Log.Warn("Сохранение настроек: " + ex.Message);
            }
        }

        /// <summary>Сохранение заблокировано после импорта настроек до перезапуска.</summary>
        public bool ConfigLocked
        {
            get { return _configLocked; }
        }

        /// <summary>Снять блокировку (используется самопроверкой импорта).</summary>
        public void UnlockConfig()
        {
            _configLocked = false;
        }

        public string ModeText
        {
            get
            {
                if (Zapret.Running && Incy.Running) return Loc.T("Обход DPI + VPN");
                if (Zapret.Running) return Loc.T("Обход DPI");
                if (Incy.Running) return Loc.T("VPN");
                return Loc.T("Прямой путь");
            }
        }

        public void ToggleBypass()
        {
            if (!Elevated)
            {
                Log.Warn("Запуск обхода требует прав администратора: перезапустите программу от имени администратора");
                return;
            }
            if (Scanner.Running)
            {
                Log.Info("Идёт подбор пресета — дождитесь результата");
                return;
            }
            _restarts = 0;
            if (Zapret.Running)
            {
                StopBypassAsync();
                return;
            }
            if (Cfg.AutoScan && Scanner.Candidates().Count > 1)
            {
                // Свежий подбор (меньше 30 минут) не повторяем: включение обхода
                // должно быть быстрым, а не 90-секундным проходом каждый раз.
                bool fresh = !string.IsNullOrEmpty(Cfg.Preset) && (DateTime.Now - Cfg.LastScanAt).TotalMinutes < 30;
                if (fresh)
                {
                    Log.Info("Пресет выбран недавним подбором: " + Cfg.Preset);
                    StartPresetAsync(Cfg.Preset);
                    return;
                }
                StartScanAndEnable();
                return;
            }
            StartPresetAsync(string.IsNullOrEmpty(Cfg.Preset) ? Zapret.PresetForScenario(Cfg.Scenario) : Cfg.Preset);
        }

        /// <summary>Остановка обхода в фоне: Kill + WaitForExit замораживали окно.</summary>
        public void StopBypassAsync()
        {
            var task = Task.Factory.StartNew(delegate { Zapret.Stop(); }, TaskScheduler.Default);
            task.ContinueWith(delegate
            {
                _restarts = 0;
                ClearKillSwitch();
                Save();
                Log.Info("Обход DPI выключен");
            }, TaskScheduler.Default);
        }

        /// <summary>Запуск конкретного пресета с сохранением выбора.</summary>
        public void StartPreset(string preset)
        {
            if (string.IsNullOrEmpty(preset))
            {
                Log.Error("Не выбран пресет обхода");
                return;
            }
            // Файл браузерного пресета мог исчезнуть после обновления zapret — пересобираем.
            if (string.Equals(Cfg.Scenario, "browser", StringComparison.OrdinalIgnoreCase) &&
                string.Equals(preset, BrowserPreset.Name, StringComparison.OrdinalIgnoreCase) &&
                !System.IO.File.Exists(System.IO.Path.Combine(Zapret.Dir, BrowserPreset.Name)))
            {
                string buildError;
                if (!BrowserPreset.Build(Zapret.Dir, Zapret.PresetForScenario("auto"), Cfg.BrowserVoice, out buildError))
                {
                    Log.Warn("Пресет браузера: " + buildError);
                }
            }
            string error;
            if (!Zapret.Start(preset, out error))
            {
                // Драйвер мог остаться в STOPPED после сбоя: поднимаем службу и пробуем ещё раз.
                Log.Warn("Обход DPI не запущен (" + error + "), пробую починить окружение");
                string repair;
                if (Zapret.RepairEnvironment(out repair))
                {
                    Log.Info("Окружение: " + repair + " — повторяю запуск");
                    if (Zapret.Start(preset, out error))
                    {
                        Cfg.Preset = preset;
                        ClearKillSwitch();
                        Save();
                        return;
                    }
                }
                else
                {
                    Log.Warn("Окружение: " + repair);
                }
                Log.Error("Обход DPI не запущен: " + error);
                if (Cfg.KillSwitch && Elevated)
                {
                    string killInfo;
                    if (KillSwitch.Enable(out killInfo))
                    {
                        Log.Warn("Kill switch: " + killInfo);
                        Notify("Kill switch", "Обход не запустился — трафик заблокирован. Включите обход или снимите блокировку в диагностике.");
                    }
                    else
                    {
                        Log.Warn("Kill switch: " + killInfo);
                    }
                }
                return;
            }
            Cfg.Preset = preset;
            ClearKillSwitch();
            Save();
        }

        /// <summary>
        /// Запуск пресета в фоновом потоке: ожидание winws занимает до 12 секунд,
        /// и в UI-потоке это замораживало окно.
        /// </summary>
        public void StartPresetAsync(string preset)
        {
            if (string.IsNullOrEmpty(preset))
            {
                Log.Error("Не выбран пресет обхода");
                return;
            }
            if (!string.IsNullOrEmpty(Cfg.Preset) && !string.Equals(Cfg.Preset, preset, StringComparison.OrdinalIgnoreCase))
            {
                Cfg.PreviousPreset = Cfg.Preset;
            }
            if (_starting)
            {
                Log.Info("Обход DPI уже запускается");
                return;
            }
            _starting = true;
            var task = Task.Factory.StartNew(delegate
            {
                string error;
                bool ok = Zapret.Start(preset, out error);
                return ok ? "" : error;
            }, TaskScheduler.Default);
            task.ContinueWith(delegate (Task<string> finished)
            {
                _starting = false;
                if (finished.IsFaulted)
                {
                    Log.Error("Обход DPI не запущен: " + finished.Exception.GetBaseException().Message);
                    return;
                }
                if (!string.IsNullOrEmpty(finished.Result))
                {
                    Log.Error("Обход DPI не запущен: " + finished.Result);
                    return;
                }
                if (Cfg.Preset != preset)
                {
                    Cfg.Preset = preset;
                    Save();
                }
                if (Cfg.RestartDiscordOnSwitch)
                {
                    Log.Info("Автоперезапуск Discord после смены пресета");
                    RestartDiscord();
                }
                if (Cfg.RollbackOnWorse && !string.IsNullOrEmpty(Cfg.PreviousPreset))
                {
                    _verifyAt = DateTime.Now.AddSeconds(9);
                    _verifiedCurrent = false;
                }
            }, TaskScheduler.Default);
        }

        /// <summary>
        /// Сторожевой таймер: если наш winws2 завершился сам, возвращаем обход и
        /// пишем причину. Число попыток ограничено, иначе получится лестница.
        /// </summary>
        public void Watch()
        {
            if (SafeMode) return;
            try { ScheduleTick(); }
            catch (Exception ex) { Log.Warn("Расписание: " + ex.Message); }
            try { NetworkTick(); }
            catch (Exception ex) { Log.Warn("Профили сетей: " + ex.Message); }
            try { SpeedWatchTick(); }
            catch (Exception ex) { Log.Warn("Сторож скорости: " + ex.Message); }
            try { AntiCheatTick(); }
            catch (Exception ex) { Log.Warn("Античит: " + ex.Message); }
            try { VerifyAfterSwitch(); }
            catch (Exception ex) { Log.Warn("Проверка после переключения: " + ex.Message); }
            try { TgWatchdogTick(); }
            catch (Exception ex) { Log.Warn("Сторож Telegram: " + ex.Message); }
            try { ApplyHourPreset(); }
            catch (Exception ex) { Log.Warn("Пресет по времени: " + ex.Message); }
            RecordHealth();
            if (!Cfg.Watchdog || !Elevated) return;
            if (_starting || Scanner.Running) return;
            if (Zapret.Running)
            {
                if (_restarts > 0 && (DateTime.Now - _lastRestartAt).TotalMinutes > 2) _restarts = 0;
                return;
            }
            if (!Zapret.WasStarted) return;
            if ((DateTime.Now - _lastRestartAt).TotalSeconds < 8) return;
            if (_restarts >= Math.Max(0, Cfg.WatchdogRestarts))
            {
                if ((DateTime.Now - _lastWatchError).TotalMinutes > 5)
                {
                    _lastWatchError = DateTime.Now;
                    Log.Error("Обход DPI несколько раз падал — автоперезапуск остановлен, проверьте журнал");
                }
                return;
            }
            _restarts++;
            _lastRestartAt = DateTime.Now;
            Log.Warn("Обход DPI упал (winws2 завершился) — перезапускаю пресет (попытка " + _restarts + " из " + Cfg.WatchdogRestarts + ")");
            StartPresetAsync(string.IsNullOrEmpty(Cfg.Preset) ? Zapret.PresetForScenario(Cfg.Scenario) : Cfg.Preset);
        }

        /// <summary>Остановка всего при выходе: иначе winws2 остаётся висеть в системе.</summary>
        /// <summary>Уведомление в трее; окно может быть скрыто — это нормально.</summary>
        public void Notify(string title, string text)
        {
            var window = Window;
            if (window != null) window.ShowToast(title, text);
        }

        /// <summary>Расписание включения и выключения обхода.</summary>
        private void ScheduleTick()
        {
            if (!Cfg.ScheduleEnabled || !Elevated) return;
            var now = DateTime.Now;
            bool first = InScheduleWindow(now, Cfg.ScheduleOn, Cfg.ScheduleOff);
            bool second = !string.IsNullOrEmpty(Cfg.ScheduleOn2) && InScheduleWindow(now, Cfg.ScheduleOn2, Cfg.ScheduleOff2);
            bool want = first || second;
            if (_scheduleState.HasValue && _scheduleState.Value == want) return;
            _scheduleState = want;
            if (want)
            {
                if (!Zapret.Running && !Scanner.Running && !Starting)
                {
                    Log.Info("Расписание: включаю обход (" + Cfg.ScheduleOn + ")");
                    ToggleBypass();
                }
                return;
            }
            if (Zapret.Running)
            {
                Log.Info("Расписание: выключаю обход (" + Cfg.ScheduleOff + ")");
                StopBypassAsync();
            }
        }

        /// <summary>Попадает ли текущее время в окно (с поддержкой окна через полночь).</summary>
        private static bool InScheduleWindow(DateTime now, string onText, string offText)
        {
            if (string.IsNullOrEmpty(onText) || string.IsNullOrEmpty(offText)) return false;
            var on = TimeOfDay(onText, new TimeSpan(8, 0, 0));
            var off = TimeOfDay(offText, new TimeSpan(23, 30, 0));
            var time = now.TimeOfDay;
            return on <= off ? (time >= on && time < off) : (time >= on || time < off);
        }

        private static TimeSpan TimeOfDay(string text, TimeSpan fallback)
        {
            TimeSpan value;
            if (!string.IsNullOrEmpty(text) && TimeSpan.TryParse(text, out value)) return value;
            return fallback;
        }

        /// <summary>Профили сетей: свой пресет для каждого Wi-Fi/подключения.</summary>
        private void NetworkTick()
        {
            if (!Cfg.NetProfilesEnabled) return;
            if ((DateTime.Now - _lastNetworkAt).TotalSeconds < 30) return;
            _lastNetworkAt = DateTime.Now;
            if (ApplyFingerprintPreset()) return;
            var name = NetworkInfo.Name();
            if (string.Equals(name, "сеть", StringComparison.OrdinalIgnoreCase)) return;
            if (string.Equals(name, _lastNetwork, StringComparison.OrdinalIgnoreCase)) return;
            _lastNetwork = name;
            Log.Info("Сеть: " + name);
            if (Cfg.NetworkPresets == null) return;
            string preset;
            if (!Cfg.NetworkPresets.TryGetValue(name, out preset) || string.IsNullOrEmpty(preset)) return;
            if (string.Equals(preset, Cfg.Preset, StringComparison.OrdinalIgnoreCase)) return;
            Log.Info("Профиль сети «" + name + "»: пресет " + preset);
            Cfg.Preset = preset;
            Save();
            if (Zapret.Running && Elevated) StartPresetAsync(preset);
        }

        /// <summary>Снять аварийную блокировку трафика, если она была включена.</summary>
        private void ClearKillSwitch()
        {
            if (!Cfg.KillSwitch) return;
            if (!KillSwitch.Active()) return;
            string info;
            KillSwitch.Disable(out info);
            Log.Info("Kill switch: " + info);
        }

        /// <summary>Запомнить текущий пресет для текущей сети.</summary>
        public void RememberNetworkPreset()
        {
            var name = NetworkInfo.Name();
            if (string.IsNullOrEmpty(name) || string.IsNullOrEmpty(Cfg.Preset))
            {
                Log.Warn("Не удалось запомнить пресет для сети");
                return;
            }
            if (Cfg.NetworkPresets == null) Cfg.NetworkPresets = new Dictionary<string, string>();
            Cfg.NetworkPresets[name] = Cfg.Preset;
            Cfg.NetProfilesEnabled = true;
            Save();
            Log.Info("Для сети «" + name + "» запомнен пресет " + Cfg.Preset);
            RememberFingerprintPreset(Cfg.Preset);
        }

        /// <summary>Запомнить пресет для отпечатка сети (MAC шлюза, подсеть, DNS, MTU).</summary>
        public void RememberFingerprintPreset(string preset)
        {
            if (string.IsNullOrEmpty(preset)) return;
            var fingerprint = NetworkInfo.FingerprintCached();
            if (string.IsNullOrEmpty(fingerprint))
            {
                // Отпечаток ещё не посчитан — досчитаем и запомним следом.
                Task.Factory.StartNew(delegate
                {
                    for (int i = 0; i < 20; i++)
                    {
                        System.Threading.Thread.Sleep(150);
                        if (!string.IsNullOrEmpty(NetworkInfo.FingerprintCached())) break;
                    }
                    var value = NetworkInfo.FingerprintCached();
                    if (string.IsNullOrEmpty(value)) return;
                    if (Cfg.FingerprintPresets == null) Cfg.FingerprintPresets = new Dictionary<string, string>();
                    Cfg.FingerprintPresets[value] = preset;
                    Cfg.NetProfilesEnabled = true;
                    Save();
                    Log.Info("Для сети " + value + " запомнен пресет " + preset);
                }, TaskScheduler.Default);
                return;
            }
            if (Cfg.FingerprintPresets == null) Cfg.FingerprintPresets = new Dictionary<string, string>();
            Cfg.FingerprintPresets[fingerprint] = preset;
            Cfg.NetProfilesEnabled = true;
            Save();
            Log.Info("Для сети " + fingerprint + " запомнен пресет " + preset);
        }

        /// <summary>Применить пресет, запомненный для этого отпечатка сети.</summary>
        private bool ApplyFingerprintPreset()
        {
            if (!Cfg.NetProfilesEnabled) return false;
            var fingerprint = NetworkInfo.FingerprintCached();
            if (string.IsNullOrEmpty(fingerprint)) return false;
            string preset;
            if (Cfg.FingerprintPresets == null || !Cfg.FingerprintPresets.TryGetValue(fingerprint, out preset) || string.IsNullOrEmpty(preset)) return false;
            if (string.Equals(preset, Cfg.Preset, StringComparison.OrdinalIgnoreCase)) return false;
            Log.Info("Сеть по отпечатку " + fingerprint + ": пресет " + preset);
            Cfg.Preset = preset;
            Save();
            if (Zapret.Running && Elevated) StartPresetAsync(preset);
            return true;
        }

        /// <summary>Сторож скорости: при падении ниже порога пишет в журнал и ищет пресет заново.</summary>
        private void SpeedWatchTick()
        {
            if (!Cfg.SpeedWatch || !Zapret.Running || _speedTesting || Scanner.Running || Starting) return;
            if ((DateTime.Now - _lastSpeedAt).TotalMinutes < Math.Max(1, Cfg.SpeedWatchMinutes)) return;
            _lastSpeedAt = DateTime.Now;
            _speedTesting = true;
            Task.Factory.StartNew(delegate
            {
                try
                {
                    var result = SpeedEngine.MeasureAsync(SpeedEngine.Urls(Cfg.SpeedTestUrl), Math.Min(Cfg.SpeedTestBytes, 4000000), 10000).GetAwaiter().GetResult();
                    Cfg.LastSpeedMbps = (int)Math.Round(result.Mbps);
                    Cfg.LastSpeedAt = DateTime.Now;
                    Cfg.SpeedHistory.Insert(0, new SpeedSample { At = DateTime.Now, Mbps = Cfg.LastSpeedMbps });
                    while (Cfg.SpeedHistory.Count > 48) Cfg.SpeedHistory.RemoveAt(Cfg.SpeedHistory.Count - 1);
                    Save();
                    if (result.Mbps <= 0)
                    {
                        Log.Warn("Сторож скорости: замер не удался");
                        return;
                    }
                    if (result.Mbps >= Cfg.SpeedWatchMinMbps)
                    {
                        Log.Info(string.Format("Сторож скорости: {0:0.0} Мбит/с — норма", result.Mbps));
                        return;
                    }
                    Log.Warn(string.Format("Сторож скорости: {0:0.0} Мбит/с ниже порога {1} — ищу пресет", result.Mbps, Cfg.SpeedWatchMinMbps));
                    Notify("Скорость упала", string.Format("{0:0.0} Мбит/с — подбираю пресет заново", result.Mbps));
                    if ((DateTime.Now - _speedDropAt).TotalMinutes > 30 && Cfg.AutoScan)
                    {
                        _speedDropAt = DateTime.Now;
                        StartScanAndEnable();
                    }
                }
                finally
                {
                    _speedTesting = false;
                }
            }, TaskScheduler.Default);
        }

        /// <summary>Проверка версии zapret на GitHub (в фоне, раз в сутки).</summary>
        public void CheckZapretVersion()
        {
            if (SafeMode) return;
            if ((DateTime.Now - _zapretCheckAt).TotalHours < 6 && Cfg.ZapretVersionCheckedAt.Date == DateTime.Now.Date) return;
            _zapretCheckAt = DateTime.Now;
            var local = ZapretUpdater.LocalVersion(Cfg.ZapretDir);
            var latest = ZapretUpdater.LatestVersionAsync(10).GetAwaiter().GetResult();
            Cfg.ZapretVersionCheckedAt = DateTime.Now;
            if (string.IsNullOrEmpty(latest))
            {
                Log.Info("Проверка версии zapret: не удалось получить данные");
                return;
            }
            Cfg.ZapretLatestVersion = latest;
            Save();
            if (!string.IsNullOrEmpty(local) && !string.Equals(local, latest, StringComparison.OrdinalIgnoreCase))
            {
                Log.Warn("Zapret устарел: локально " + local + ", на GitHub " + latest);
                Notify("Zapret " + latest, "Установлена версия " + local + " — стоит обновить пресеты");
            }
            else
            {
                Log.Info("Zapret актуален: " + local);
            }
        }

        /// <summary>Состояние IPv6 на активном адаптере.</summary>
        public string Ipv6State()
        {
            var adapter = NetworkInfo.AdapterName;
            if (string.IsNullOrEmpty(adapter))
            {
                NetworkInfo.ProbeAdapter();
                return "определяется…";
            }
            var bound = NetworkInfo.Ipv6BoundCached(adapter);
            if (!bound.HasValue) return adapter + ": проверяется…";
            return adapter + ": IPv6 " + (bound.Value ? "включён" : "выключен");
        }

        /// <summary>Выключить или включить IPv6 на активном адаптере.</summary>
        public void SetIpv6(bool enabled)
        {
            if (SafeMode)
            {
                Log.Warn("Безопасный режим: IPv6 не меняется");
                return;
            }
            if (!Elevated)
            {
                Log.Warn("Изменение IPv6 требует прав администратора");
                return;
            }
            var adapter = NetworkInfo.AdapterName;
            if (string.IsNullOrEmpty(adapter))
            {
                Log.Warn("Не определён активный адаптер — повторите через секунду");
                NetworkInfo.ProbeAdapter();
                return;
            }
            string error;
            if (NetworkInfo.SetIpv6(adapter, enabled, out error))
            {
                Cfg.Ipv6DisabledAdapter = enabled ? "" : adapter;
                Save();
                Log.Info("IPv6 " + (enabled ? "включён" : "выключен") + " на адаптере " + adapter);
            }
            else
            {
                Log.Error("Не удалось изменить IPv6: " + error);
            }
        }

        /// <summary>Включить или выключить LAN-прокси для телефона.</summary>
        public void ToggleLanProxy()
        {
            if (SafeMode)
            {
                Log.Warn("Безопасный режим: LAN-прокси не запускается");
                return;
            }
            if (Lan.Running)
            {
                Lan.Stop();
                Cfg.LanProxyEnabled = false;
                Save();
                return;
            }
            var password = Lan.EnsurePassword();
            string error;
            if (!Lan.Start(out error))
            {
                Log.Error("LAN-прокси: " + error);
                return;
            }
            Cfg.LanProxyEnabled = true;
            Save();
            if (Cfg.LanProxyAllowLan) Log.Warn("LAN-прокси доступен в локальной сети: логин " + Cfg.LanProxyUser + ", пароль задан (" + password.Length + " символов)");
            else Log.Info("LAN-прокси доступен только с этого компьютера");
        }
        /// <summary>
        /// После смены пресета проверяем, что стало не хуже. Если доступных целей
        /// заметно меньше, возвращаем предыдущий пресет (защита от «плохого» выбора).
        /// </summary>
        private void VerifyAfterSwitch()
        {
            if (!Cfg.RollbackOnWorse || _verifiedCurrent || _verifyAt == DateTime.MinValue) return;
            if (DateTime.Now < _verifyAt) return;
            _verifiedCurrent = true;
            if (!Zapret.Running || Scanner.Running || Starting) return;
            var previous = Cfg.PreviousPreset;
            if (string.IsNullOrEmpty(previous) || string.Equals(previous, Cfg.Preset, StringComparison.OrdinalIgnoreCase)) return;
            Task.Factory.StartNew(delegate
            {
                try
                {
                    var targets = CheckEngine.WithEssentials(Cfg.Targets);
                    var results = CheckEngine.RunAsync(targets, 6).GetAwaiter().GetResult();
                    int ok = 0;
                    foreach (var result in results) if (result.Ok) ok++;
                    int before = Cfg.LastOkCount;
                    Cfg.LastOkCount = ok;
                    Save();
                    Log.Info("Проверка после переключения: " + ok + " из " + results.Count);
                    if (before > 0 && ok + 2 < before)
                    {
                        Log.Warn("Пресет " + Cfg.Preset + " хуже предыдущего (" + ok + " против " + before + ") — возвращаю " + previous);
                        Notify("Откат пресета", previous + " оказался лучше — возвращаю");
                        StartPresetAsync(previous);
                    }
                }
                catch (Exception ex)
                {
                    Log.Warn("Проверка после переключения: " + ex.Message);
                }
            }, TaskScheduler.Default);
        }

        /// <summary>Пауза обхода, пока запущен античит: WinDivert с ним конфликтует.</summary>
        private void AntiCheatTick()
        {
            if (!Cfg.AntiCheatPause) return;
            if ((DateTime.Now - _antiCheckAt).TotalSeconds < 5) return;
            _antiCheckAt = DateTime.Now;
            var found = AntiCheatProcesses();
            if (found.Length > 0 && !_antiPaused && Zapret.Running)
            {
                _antiPaused = true;
                Log.Warn("Античит (" + string.Join(", ", found) + ") — обход приостановлен");
                Notify("Античит", "Обход приостановлен: " + string.Join(", ", found));
                StopBypassAsync();
                return;
            }
            if (found.Length == 0 && _antiPaused)
            {
                _antiPaused = false;
                Log.Info("Античит закрыт — возвращаю обход");
                StartPresetAsync(string.IsNullOrEmpty(Cfg.Preset) ? Zapret.PresetForScenario(Cfg.Scenario) : Cfg.Preset);
            }
        }

        private string[] AntiCheatProcesses()
        {
            var result = new List<string>();
            foreach (var raw in (Cfg.AntiCheatList ?? "").Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                var name = raw.Trim();
                if (name.Length == 0) continue;
                try
                {
                    var processes = Process.GetProcessesByName(name);
                    if (processes.Length > 0) result.Add(name);
                    foreach (var process in processes) { try { process.Dispose(); } catch { } }
                }
                catch
                {
                }
            }
            return result.ToArray();
        }

        /// <summary>Другие средства обхода, которые могут мешать.</summary>
        public string Conflicts()
        {
            var list = new List<string>();
            int foreign = Zapret.ForeignCount();
            if (foreign > 0) list.Add("чужой winws: " + foreign);
            foreach (var name in new string[] { "goodbyedpi", "GoodbyeDPI", "spoofdpi", "SpoofDPI", "Proxifier" })
            {
                try
                {
                    var processes = Process.GetProcessesByName(name);
                    if (processes.Length > 0) list.Add(name);
                    foreach (var process in processes) { try { process.Dispose(); } catch { } }
                }
                catch
                {
                }
            }
            return list.Count == 0 ? "конфликтов не найдено" : string.Join(", ", list.ToArray());
        }

        /// <summary>Один файл с диагностикой для разбора проблем (без секретов).</summary>
        public string ExportDiagnostics()
        {
            try
            {
                var path = Path.Combine(Store.DataDir, "diagnostics-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".txt");
                var builder = new StringBuilder();
                builder.AppendLine("Запрет " + Version + " · " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
                builder.AppendLine("Права администратора: " + (Elevated ? "да" : "нет") + ", безопасный режим: " + (SafeMode ? "да" : "нет"));
                builder.AppendLine("Профиль TLS: " + TlsSetup.Title(Cfg.TlsMode));
                builder.AppendLine("Сеть: " + NetworkInfo.Name() + " · " + Ipv6State() + " · DoH: " + NetworkInfo.DohState());
                builder.AppendLine("zapret: " + Cfg.ZapretDir);
                builder.AppendLine("  версия: " + ZapretUpdater.LocalVersion(Cfg.ZapretDir) + " (GitHub " + Cfg.ZapretLatestVersion + ")");
                builder.AppendLine("  драйвер: " + Zapret.DriverState() + ", ipset: " + ZapretLists.IpsetState(Cfg.ZapretDir));
                builder.AppendLine("Обход: " + (Zapret.Running ? "запущен" : "остановлен") + ", пресет: " + Cfg.Preset + ", предыдущий: " + Cfg.PreviousPreset);
                builder.AppendLine("Конфликты: " + Conflicts());
                if (LastDiagnosis != null)
                {
                    builder.AppendLine("Диагноз DPI: " + LastDiagnosis.Summary);
                    builder.AppendLine("  " + LastDiagnosis.Recommendation);
                    foreach (var row in LastDiagnosis.Rows) builder.AppendLine("  " + (row.Ok ? "ok " : "-- ") + row.Name + ": " + row.Verdict);
                }
                builder.AppendLine("LAN-прокси: " + (Lan.Running ? "запущен " + Lan.Address + " (" + Lan.BindText + ")" : "выключен"));
                builder.AppendLine("Команда пресета: " + Zapret.DescribeCommand(Cfg.Preset));
                builder.AppendLine();
                builder.AppendLine("=== конфиг (секреты вырезаны) ===");
                try
                {
                    var json = File.ReadAllText(Store.ConfigPath, Encoding.UTF8);
                    json = System.Text.RegularExpressions.Regex.Replace(json, "\"LanProxyPasswordEnc\"\\s*:\\s*\"[^\"]*\"", "\"LanProxyPasswordEnc\": \"\"");
                    json = System.Text.RegularExpressions.Regex.Replace(json, "\"LanProxyPassword\"\\s*:\\s*\"[^\"]*\"", "\"LanProxyPassword\": \"\"");
                    builder.AppendLine(json);
                }
                catch
                {
                    builder.AppendLine("(конфиг не прочитать)");
                }
                builder.AppendLine("=== последние записи журнала ===");
                var lines = Log.Snapshot();
                int start = Math.Max(0, lines.Count - 80);
                for (int i = start; i < lines.Count; i++)
                {
                    builder.AppendLine(lines[i].At.ToString("HH:mm:ss") + " [" + lines[i].Level + "] " + lines[i].Text);
                }
                File.WriteAllText(path, builder.ToString(), new UTF8Encoding(false));
                Log.Info("Диагностика сохранена: " + path);
                return path;
            }
            catch (Exception ex)
            {
                Log.Error("Не удалось сохранить диагностику: " + ex.Message);
                return "";
            }
        }

        /// <summary>Добавить домен в список обхода и перезапустить пресет.</summary>
        public bool AddDomain(string domain)
        {
            string error;
            if (!ZapretLists.AddDomain(Cfg.ZapretDir, domain, out error))
            {
                Log.Warn("Домен не добавлен: " + error);
                return false;
            }
            Log.Info("Домен добавлен в обход: " + domain);
            if (Zapret.Running) StartPresetAsync(Cfg.Preset);
            return true;
        }

        /// <summary>Удалить домен из списка обхода.</summary>
        public bool RemoveDomain(string domain)
        {
            string error;
            if (!ZapretLists.RemoveDomain(Cfg.ZapretDir, domain, out error))
            {
                Log.Warn("Домен не удалён: " + error);
                return false;
            }
            Log.Info("Домен убран из обхода: " + domain);
            if (Zapret.Running) StartPresetAsync(Cfg.Preset);
            return true;
        }

        /// <summary>Определить MTU в фоне (ICMP с запретом фрагментации).</summary>
        public void MeasureMtuNow()
        {
            Task.Factory.StartNew(delegate
            {
                string detail;
                int mtu = NetworkInfo.MeasureMtu(out detail);
                if (mtu > 0)
                {
                    Cfg.Mtu = mtu;
                    Save();
                }
                Log.Info("MTU: " + detail);
            }, TaskScheduler.Default);
        }

        /// <summary>Восстановить полный ipset из резервной копии.</summary>
        public void RestoreIpset()
        {
            if (!Elevated)
            {
                Log.Warn("Восстановление ipset требует прав администратора");
                return;
            }
            string error;
            if (ZapretLists.RestoreIpset(Cfg.ZapretDir, out error))
            {
                Log.Info("ipset восстановлен из резервной копии");
                if (Zapret.Running) StartPresetAsync(Cfg.Preset);
            }
            else
            {
                Log.Error("ipset не восстановлен: " + error);
            }
        }

        /// <summary>Включить или выключить DoH (Windows 11).</summary>
        public void SetDoh(bool enabled)
        {
            if (SafeMode)
            {
                Log.Warn("Безопасный режим: DoH не меняется");
                return;
            }
            if (!Elevated)
            {
                Log.Warn("Изменение DoH требует прав администратора");
                return;
            }
            string error;
            if (!NetworkInfo.SetDoh(enabled, out error))
            {
                Log.Error("DoH: " + error);
                return;
            }
            Log.Info("DoH " + (enabled ? "включён" : "выключен") + ", сейчас: " + NetworkInfo.DohState());
        }

        /// <summary>Экспорт настроек в выбранный файл.</summary>
        public bool ExportConfig(string path, out string error)
        {
            error = "";
            try
            {
                File.Copy(Store.ConfigPath, path, true);
                Log.Info("Настройки сохранены в " + path);
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                Log.Error("Экспорт настроек: " + ex.Message);
                return false;
            }
        }

        /// <summary>Импорт настроек: файл проверяется и применяется при перезапуске.</summary>
        public bool ImportConfig(string path, out string error)
        {
            error = "";
            try
            {
                var text = File.ReadAllText(path, Encoding.UTF8);
                var imported = new JavaScriptSerializer().Deserialize<AppConfig>(text);
                if (imported == null)
                {
                    error = "файл не похож на настройки";
                    return false;
                }
                if (File.Exists(Store.ConfigPath)) File.Copy(Store.ConfigPath, Store.ConfigPath + ".before-import", true);
                // Блокируем сохранение: иначе старый конфиг в памяти перезапишет импортированный при выходе.
                _configLocked = true;
                File.Copy(path, Store.ConfigPath, true);
                Log.Info("Настройки импортированы из " + path + " — нужен перезапуск");
                return true;
            }
            catch (Exception ex)
            {
                error = "не удалось прочитать настройки: " + ex.Message;
                return false;
            }
        }

        /// <summary>Перезапустить программу (после импорта настроек).</summary>
        public void RestartApp()
        {
            try
            {
                Process.Start(new ProcessStartInfo
                {
                    FileName = Process.GetCurrentProcess().MainModule.FileName,
                    UseShellExecute = true
                });
            }
            catch
            {
            }
            if (Window != null) Window.ExitApplication();
        }

        /// <summary>Скачать и установить обновление zapret с откатом при ошибке.</summary>
        public void UpdateZapret()
        {
            if (SafeMode)
            {
                Log.Warn("Безопасный режим: обновление zapret не выполняется");
                return;
            }
            var oldDir = Cfg.ZapretDir;
            Task.Factory.StartNew(delegate
            {
                string error;
                var newDir = ZapretUpdater.DownloadAndPrepare(oldDir, out error, delegate (string message) { Log.Info(message); });
                if (string.IsNullOrEmpty(newDir))
                {
                    Log.Error("Обновление zapret не удалось: " + error + " — остаёмся на " + oldDir);
                    return;
                }
                var version = ZapretUpdater.LocalVersion(newDir);
                if (string.IsNullOrEmpty(version))
                {
                    Log.Error("Обновление zapret: в новой папке нет service.bat — откат");
                    return;
                }
                Cfg.ZapretDir = newDir;
                Cfg.Presets.Clear();
                Cfg.Presets.AddRange(Zapret.ScanPresets());
                if (Cfg.Presets.Count == 0 || !Cfg.Presets.Contains(Cfg.Preset))
                {
                    Cfg.Preset = Cfg.Presets.Contains("general.bat") ? "general.bat" : (Cfg.Presets.Count > 0 ? Cfg.Presets[0] : "");
                }
                Save();
                Log.Info("zapret обновлён до " + version + ": " + newDir);
                Notify("zapret " + version, "Новая версия установлена");
                if (Zapret.Running) StartPresetAsync(Cfg.Preset);
            }, TaskScheduler.Default);
        }

        /// <summary>Последний диагноз DPI (null — ещё не запускали).</summary>
        public DpiDiagnosis LastDiagnosis;
        private bool _diagnosing;

        /// <summary>Диагноз DPI: проверяет цели и объясняет причины блокировок.</summary>
        public void Diagnose()
        {
            if (_diagnosing) return;
            _diagnosing = true;
            Log.Info("Диагноз DPI: проверяю цели…");
            Task.Factory.StartNew(delegate
            {
                try
                {
                    var targets = CheckEngine.WithEssentials(Cfg.Targets);
                    var results = CheckEngine.RunAsync(targets, 8).GetAwaiter().GetResult();
                    var diagnosis = DpiDiagnosis.Build(results, Cfg.Presets);
                    LastDiagnosis = diagnosis;
                    Cfg.LastOkCount = diagnosis.Rows.FindAll(delegate (DiagnosisRow row) { return row.Ok; }).Count;
                    Save();
                    Log.Info("Диагноз DPI: " + diagnosis.Summary);
                    if (!string.IsNullOrEmpty(diagnosis.Recommendation)) Log.Info("  " + diagnosis.Recommendation);
                    foreach (var row in diagnosis.Rows)
                    {
                        if (!row.Ok) Log.Info("  " + row.Name + ": " + row.Verdict);
                    }
                }
                catch (Exception ex)
                {
                    Log.Warn("Диагноз DPI не выполнен: " + ex.Message);
                }
                finally
                {
                    _diagnosing = false;
                }
            }, TaskScheduler.Default);
        }

        /// <summary>Текущее состояние одной строкой для чёрного ящика.</summary>
        public string DescribeState()
        {
            var builder = new StringBuilder();
            builder.AppendLine("Права: " + (Elevated ? "администратор" : "без прав") + (SafeMode ? " · безопасный режим" : ""));
            builder.AppendLine("Сеть: " + NetworkInfo.Name() + " · отпечаток " + NetworkInfo.FingerprintCached());
            builder.AppendLine("Обход: " + (Zapret.Running ? "запущен" : "остановлен") + " · пресет " + Cfg.Preset + " · драйвер " + Zapret.DriverState());
            builder.AppendLine("Команда: " + Zapret.DescribeCommand(Cfg.Preset));
            builder.AppendLine("VPN: " + (Incy.Running ? "включён" : "выключен") + " · Telegram: " + (Tg.Running ? "мост запущен" : "мост выключен"));
            builder.AppendLine("LAN-прокси: " + (Lan.Running ? Lan.Address : "выключен"));
            return builder.ToString();
        }

        /// <summary>Сохранить чёрный ящик по кнопке.</summary>
        public string DumpBlackBox()
        {
            var path = BlackBox.Dump("по запросу из диагностики", null);
            if (!string.IsNullOrEmpty(path)) Log.Info("Чёрный ящик сохранён: " + path);
            else Log.Warn("Не удалось сохранить чёрный ящик");
            return path;
        }

        /// <summary>Запомнить пресет для текущего часа: к вечеру у провайдера другие правила.</summary>
        public void RememberHourPreset(string preset)
        {
            if (string.IsNullOrEmpty(preset)) return;
            if (Cfg.HourPresets == null) Cfg.HourPresets = new Dictionary<string, string>();
            Cfg.HourPresets[DateTime.Now.Hour.ToString()] = preset;
            Save();
            Log.Info("Для " + DateTime.Now.Hour + ":00 запомнен пресет " + preset);
        }

        /// <summary>Переключить пресет по времени суток, если он отличается.</summary>
        private void ApplyHourPreset()
        {
            if (!Cfg.TimeOfDayPresets || !Cfg.NetProfilesEnabled) return;
            if (!Zapret.Running || Scanner.Running || Starting || !Elevated) return;
            if ((DateTime.Now - _hourCheckAt).TotalMinutes < 10) return;
            _hourCheckAt = DateTime.Now;
            string preset;
            if (Cfg.HourPresets == null || !Cfg.HourPresets.TryGetValue(DateTime.Now.Hour.ToString(), out preset) || string.IsNullOrEmpty(preset)) return;
            if (string.Equals(preset, Cfg.Preset, StringComparison.OrdinalIgnoreCase)) return;
            Log.Info("Пресет по времени суток (" + DateTime.Now.Hour + ":00): " + preset);
            Cfg.Preset = preset;
            Save();
            StartPresetAsync(preset);
        }

        /// <summary>Отчёт «плохо работает»: здоровье, диагноз, состояние, конфиг без секретов и журнал.</summary>
        public string ExportProblemReport()
        {
            try
            {
                var path = Path.Combine(Store.DataDir, "problem-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".txt");
                var builder = new StringBuilder();
                builder.AppendLine("Запрет " + Version + " · " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
                builder.AppendLine(DescribeState());
                int total = CheckEngine.WithEssentials(Cfg.Targets).Count;
                int ok = (int)Math.Min(total, Math.Max(0, Cfg.LastOkCount));
                double speed = Cfg.SpeedHistory != null && Cfg.SpeedHistory.Count > 0 ? Cfg.SpeedHistory[0].Mbps : 0;
                int ping = Cfg.ScanHistory != null && Cfg.ScanHistory.Count > 0 ? Cfg.ScanHistory[0].Ping : 0;
                double stability = Cfg.LastStability > 0 ? Cfg.LastStability : (Cfg.ScanHistory != null && Cfg.ScanHistory.Count > 0 ? Cfg.ScanHistory[0].Stability : 0);
                int health = HealthScore.Compute(ok, total, speed, ping, stability);
                builder.AppendLine("Здоровье: " + health + " (" + HealthScore.Label(health) + ") · " + HealthScore.Breakdown(ok, total, speed, ping, stability));
                builder.AppendLine("Конфликты: " + Conflicts());
                if (LastDiagnosis != null)
                {
                    builder.AppendLine("Диагноз DPI: " + LastDiagnosis.Summary);
                    builder.AppendLine("  " + LastDiagnosis.Recommendation);
                    foreach (var row in LastDiagnosis.Rows) builder.AppendLine("  " + (row.Ok ? "ok " : "-- ") + row.Name + ": " + row.Verdict);
                }
                else
                {
                    builder.AppendLine("Диагноз DPI: не запускался (кнопка «Диагностировать» в Диагностике)");
                }
                builder.AppendLine();
                builder.AppendLine("=== конфиг (секреты вырезаны) ===");
                try
                {
                    var json = File.ReadAllText(Store.ConfigPath, Encoding.UTF8);
                    json = System.Text.RegularExpressions.Regex.Replace(json, "\"LanProxyPasswordEnc\"\\s*:\\s*\"[^\"]*\"", "\"LanProxyPasswordEnc\": \"\"");
                    json = System.Text.RegularExpressions.Regex.Replace(json, "\"LanProxyPassword\"\\s*:\\s*\"[^\"]*\"", "\"LanProxyPassword\": \"\"");
                    builder.AppendLine(json);
                }
                catch
                {
                    builder.AppendLine("(конфиг не прочитать)");
                }
                builder.AppendLine("=== журнал (последние 80) ===");
                var lines = Log.Snapshot();
                int start = Math.Max(0, lines.Count - 80);
                for (int i = start; i < lines.Count; i++)
                {
                    builder.AppendLine(lines[i].At.ToString("HH:mm:ss") + " [" + lines[i].Level + "] " + lines[i].Text);
                }
                File.WriteAllText(path, builder.ToString(), new UTF8Encoding(false));
                Log.Info("Отчёт «плохо работает» сохранён: " + path);
                return path;
            }
            catch (Exception ex)
            {
                Log.Error("Не удалось собрать отчёт: " + ex.Message);
                return "";
            }
        }

        /// <summary>Вернуть настройки из снимка и перезапуститься.</summary>
        public bool RestoreSnapshot(string path, out string error)
        {
            error = "";
            if (!ConfigHistory.Restore(path, Store.ConfigPath, out error)) return false;
            _configLocked = true;
            Log.Info("Настройки возвращены из снимка " + Path.GetFileName(path) + " — перезапуск");
            return true;
        }

        /// <summary>Сторож Telegram-моста: поднять упавший прокси и обновить ссылку.</summary>
        public void TgWatchdogTick()
        {
            if (SafeMode) return;
            TgWatchdogRun();
        }

        /// <summary>
        /// Проверка и перезапуск моста. Возвращает true, если запущен перезапуск.
        /// Вынесено из тика, чтобы самопроверка могла вызвать без безопасного режима.
        /// </summary>
        public bool TgWatchdogRun()
        {
            if (!Cfg.TgWatchdog || !Tg.Configured) return false;
            if ((DateTime.Now - _tgCheckAt).TotalSeconds < 20) return false;
            _tgCheckAt = DateTime.Now;
            if (Tg.Running)
            {
                Tg.TryReadLinkFromConfig();
                return false;
            }
            if (_tgRestarts >= 3)
            {
                Log.Warn("Мост Telegram не поднимается — сторож остановлен, проверьте журнал");
                return false;
            }
            _tgRestarts++;
            Log.Warn("Мост Telegram не работает — перезапускаю (" + _tgRestarts + " из 3)");
            Task.Factory.StartNew(delegate
            {
                string error;
                if (Tg.Start(out error))
                {
                    _tgRestarts = 0;
                    Notify("Telegram", "Мост перезапущен, ссылка обновлена");
                }
                else
                {
                    Log.Warn("Мост Telegram не поднялся: " + error);
                }
            }, TaskScheduler.Default);
            return true;
        }

        public void Shutdown(bool force = false)
        {
            try
            {
                if (force || Cfg.StopOnExit)
                {
                    if (Zapret.Running) Zapret.Stop();
                    if (Incy.Running) Incy.Stop();
                    if (Tg.Running) Tg.Stop();
                    if (Cfg.SystemProxy)
                    {
                        string error;
                        if (SystemProxy.Restore(Cfg.ProxyBackup, out error))
                        {
                            Cfg.SystemProxy = false;
                            Log.Info("Системный прокси возвращён как был");
                        }
                        else if (error.Length > 0)
                        {
                            Log.Warn("Не удалось вернуть системный прокси: " + error);
                        }
                    }
                }
                string browserInfo;
                BrowserProxy.Restore(this, out browserInfo);
                SaveNow();
            }
            catch (Exception ex)
            {
                Log.Warn("Ошибка при завершении: " + ex.Message);
            }
        }

        /// <summary>Включить или снять системный прокси на локальный SOCKS INCY.</summary>
        public void SetSystemProxy(bool enabled)
        {
            if (SafeMode)
            {
                Log.Warn("Безопасный режим: системный прокси не меняется");
                return;
            }
            if (enabled)
            {
                if (!Incy.Installed)
                {
                    Log.Warn("INCY не найден — включите VPN и укажите путь к incy.exe");
                    return;
                }
                if (string.IsNullOrEmpty(Cfg.ProxyBackup)) Cfg.ProxyBackup = SystemProxy.Snapshot();
                string error;
                SystemProxy.ApplyProxy(true, "127.0.0.1", Incy.Port, out error);
                if (!string.IsNullOrEmpty(error))
                {
                    Log.Error("Системный прокси не включён: " + error);
                    return;
                }
                Cfg.SystemProxy = true;
                Save();
                Log.Info("Системный прокси включён: socks=127.0.0.1:" + Incy.Port);
                return;
            }
            string restoreError;
            if (!SystemProxy.Restore(Cfg.ProxyBackup, out restoreError) && restoreError.Length > 0)
            {
                Log.Warn("Не удалось вернуть системный прокси: " + restoreError);
            }
            Cfg.SystemProxy = false;
            Save();
            Log.Info("Системный прокси выключен");
        }

        /// <summary>
        /// Проверка маршрута Discord: напрямую и через SOCKS5 INCY. Показывает,
        /// идёт ли трафик через туннель и пускает ли он Discord.
        /// </summary>
        public void CheckDiscordRoute()
        {
            Log.Info("Проверка маршрута Discord…");
            Task.Factory.StartNew(delegate
            {
                var targets = new List<TargetDef> { new TargetDef { Name = "Discord", Url = "https://discord.com", Kind = "http" } };
                var direct = CheckEngine.RunAsync(targets, 8).GetAwaiter().GetResult();
                if (direct.Count > 0 && direct[0].Ok) Log.Info("Discord напрямую: доступен (" + direct[0].Ms + " мс)");
                else if (direct.Count > 0) Log.Warn("Discord напрямую: " + (string.IsNullOrEmpty(direct[0].Cause) ? "недоступен" : direct[0].Cause));
                var vpn = SocksProbe.Test("127.0.0.1", Incy.Port, "discord.com", 443, 12000);
                if (vpn == "ok") Log.Info("Discord через VPN: доступен");
                else Log.Warn("Discord через VPN: " + vpn + " — похоже, трафик идёт мимо туннеля");
            }, TaskScheduler.Default);
        }

        /// <summary>Подбор пресета и включение лучшего: кнопка на Главной и включение обхода.</summary>
        public void StartScanAndEnable()
        {
            if (Scanner.Running) return;
            if (!Elevated)
            {
                Log.Warn("Подбор пресета требует прав администратора");
                return;
            }
            if (Zapret.Running)
            {
                Log.Info("Подбор пресета: текущий обход будет остановлен, чтобы проверить кандидатов");
            }
            var task = Scanner.RunAsync();
            task.ContinueWith(delegate (Task<List<PresetScanResult>> finished)
            {
                if (finished.IsFaulted)
                {
                    Log.Error("Подбор пресета не удался: " + finished.Exception.GetBaseException().Message);
                    return;
                }
                if (Scanner.Cancelled)
                {
                    Log.Info("Подбор пресета отменён пользователем");
                    return;
                }
                var best = Scanner.Best;
                if (string.IsNullOrEmpty(best))
                {
                    Log.Warn("Автоподбор не нашёл рабочий пресет — оставляю текущий выбор");
                    return;
                }
                Cfg.LastScanAt = DateTime.Now;
                var chosen = Scanner.Snapshot().Where(r => r.Preset == best).FirstOrDefault();
                if (chosen != null)
                {
                    Cfg.LastStability = chosen.Stability;
                    Cfg.ScanHistory.Insert(0, new ScanHistoryEntry { At = DateTime.Now, Preset = chosen.Preset, Ok = chosen.Ok, Total = chosen.Total, Ping = chosen.Ping, Mbps = chosen.Mbps, Stability = chosen.Stability });
                try { Cfg.BestPresets[NetworkInfo.Name()] = chosen.Preset; } catch { }
                    while (Cfg.ScanHistory.Count > 10) Cfg.ScanHistory.RemoveAt(Cfg.ScanHistory.Count - 1);
                    Save();
                }
                RememberFingerprintPreset(best);
                RememberHourPreset(best);
                StartPresetAsync(best);
            }, TaskScheduler.Default);
        }

        public void CancelScan()
        {
            Scanner.Cancel();
        }

        public void ToggleVpn()
        {
            if (Incy.Running)
            {
                Task.Factory.StartNew(delegate { Incy.Stop(); }, TaskScheduler.Default);
                return;
            }
            Incy.StartAsync();
        }

        public void ApplyScenario(string scenario)
        {
            Cfg.Scenario = scenario;
            if (scenario == "stream")
            {
                Cfg.Quic = false;
                Cfg.DiscordUdp = true;
            }
            else if (scenario == "games")
            {
                Cfg.Quic = false;
                Cfg.DiscordUdp = true;
            }
            else if (scenario == "max")
            {
                Cfg.Quic = true;
                Cfg.DiscordUdp = true;
            }
            else if (scenario == "browser")
            {
                // Браузер в приоритете: QUIC выключен, чтобы Chrome/Edge/Firefox шли по TCP 443 —
                // это самый предсказуемый путь для обхода DPI.
                Cfg.Quic = false;
                Cfg.DiscordUdp = true;
            }
            else
            {
                Cfg.Quic = false;
                Cfg.DiscordUdp = true;
            }
            var preset = Zapret.PresetForScenario(scenario);
            if (scenario == "browser")
            {
                // «Только браузер»: собираем пресет с фильтрами TCP 80/443 и UDP 443.
                string buildError;
                if (BrowserPreset.Build(Zapret.Dir, preset, Cfg.BrowserVoice, out buildError))
                {
                    preset = BrowserPreset.Name;
                    if (!Cfg.Presets.Contains(BrowserPreset.Name)) Cfg.Presets.Add(BrowserPreset.Name);
                    Log.Info("Пресет браузера: " + BrowserPreset.Name + " (TCP 80,443 · UDP 443)");
                }
                else
                {
                    Log.Warn("Не удалось собрать пресет для браузера: " + buildError + " — остаётся " + preset);
                }
            }
            if (!string.IsNullOrEmpty(preset))
            {
                Cfg.Preset = preset;
                if (Zapret.Running && Elevated)
                {
                    string error;
                    Zapret.Start(preset, out error);
                }
            }
            Log.Info("Сценарий: " + ScenarioTitle(scenario) + (string.IsNullOrEmpty(preset) ? "" : " · пресет " + preset));
            Save();
        }

        public static string ScenarioTitle(string scenario)
        {
            switch (scenario)
            {
                case "games": return "Игры";
                case "stream": return "Стримы";
                case "max": return "Максимум";
                case "browser": return "Браузер";
                default: return "Просто работает";
            }
        }
    }
}
