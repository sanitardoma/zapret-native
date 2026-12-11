using System;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace ZapretNative
{
    /// <summary>
    /// Telegram через tg-ws-proxy (Flowseal): локальный MTProto-прокси, который
    /// поднимает WebSocket-туннель к Telegram и печатает ссылку tg://proxy.
    /// Программа умеет скачать релиз, запустить, поймать ссылку и открыть её.
    /// </summary>
    public sealed class TgBridge
    {
        public const string DownloadUrl = "https://github.com/Flowseal/tg-ws-proxy/releases/latest/download/TgWsProxy_windows.exe";

        private readonly AppConfig _cfg;
        private readonly Journal _log;
        private readonly Action _save;
        private readonly object _gate = new object();
        private Process _process;
        private readonly System.Collections.Generic.List<string> _output = new System.Collections.Generic.List<string>();

        public TgBridge(AppConfig cfg, Journal log, Action save)
        {
            _cfg = cfg;
            _log = log;
            _save = save;
        }

        public bool Configured
        {
            get
            {
                if (string.IsNullOrEmpty(_cfg.TgExe) || !File.Exists(_cfg.TgExe)) return false;
                try { return new FileInfo(_cfg.TgExe).Length > 5 * 1024 * 1024; } catch { return false; }
            }
        }

        public int Port
        {
            get { return _cfg.TgPort <= 0 ? 1443 : _cfg.TgPort; }
        }

        public string Link
        {
            get { return _cfg.TgLink ?? ""; }
        }

        public bool Running
        {
            get
            {
                lock (_gate)
                {
                    if (_process != null)
                    {
                        try
                        {
                            if (!_process.HasExited) return true;
                        }
                        catch
                        {
                        }
                    }
                }
                try
                {
                    foreach (var process in Process.GetProcessesByName("TgWsProxy_windows"))
                    {
                        try { process.Dispose(); } catch { }
                        return true;
                    }
                }
                catch
                {
                }
                return false;
            }
        }

        /// <summary>Папка для инструментов: рядом с программой, иначе в LocalAppData (Program Files).</summary>
        private static string WritableToolsDir()
        {
            var candidates = new System.Collections.Generic.List<string>();
            candidates.Add(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "tools", "tg-ws-proxy"));
            candidates.Add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ZapretNative", "tools", "tg-ws-proxy"));
            foreach (var dir in candidates)
            {
                try
                {
                    Directory.CreateDirectory(dir);
                    var probe = Path.Combine(dir, ".write-test");
                    File.WriteAllText(probe, "ok");
                    File.Delete(probe);
                    return dir;
                }
                catch
                {
                }
            }
            return candidates[candidates.Count - 1];
        }

        /// <summary>SHA-256 файла TgWsProxy_windows.exe из последнего релиза GitHub.</summary>
        private static string FetchExpectedSha()
        {
            try
            {
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromSeconds(20);
                    client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ZapretNative/" + App.Version);
                    var json = client.GetStringAsync("https://api.github.com/repos/Flowseal/tg-ws-proxy/releases/latest").GetAwaiter().GetResult();
                    int index = json.IndexOf("TgWsProxy_windows.exe", StringComparison.Ordinal);
                    if (index < 0) return "";
                    int digest = json.IndexOf("\"digest\"", index, StringComparison.Ordinal);
                    if (digest < 0) return "";
                    int first = json.IndexOf('"', digest + 8);
                    if (first < 0) return "";
                    int second = json.IndexOf('"', first + 1);
                    return second > first ? json.Substring(first + 1, second - first - 1) : "";
                }
            }
            catch
            {
                return "";
            }
        }


        /// <summary>Скачать последний релиз в папку tools и прописать путь.</summary>
        public bool Download(out string error)
        {
            error = "";
            var folder = WritableToolsDir();
            var target = Path.Combine(folder, "TgWsProxy_windows.exe");
            var temp = target + ".download";
            try
            {
                Directory.CreateDirectory(folder);
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromMinutes(10);
                    client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ZapretNative/" + App.Version);
                    using (var response = client.GetAsync(DownloadUrl, HttpCompletionOption.ResponseHeadersRead).GetAwaiter().GetResult())
                    {
                        if (!response.IsSuccessStatusCode)
                        {
                            error = "GitHub ответил " + (int)response.StatusCode;
                            return false;
                        }
                        long expected = response.Content.Headers.ContentLength.HasValue ? response.Content.Headers.ContentLength.Value : 0;
                        long total = 0;
                        using (var input = response.Content.ReadAsStreamAsync().GetAwaiter().GetResult())
                        using (var output = File.Create(temp))
                        {
                            var buffer = new byte[128 * 1024];
                            while (true)
                            {
                                int read = input.Read(buffer, 0, buffer.Length);
                                if (read <= 0) break;
                                output.Write(buffer, 0, read);
                                total += read;
                            }
                        }
                        if (expected > 0 && total != expected)
                        {
                            error = "скачано " + total + " из " + expected + " байт — загрузка прервана";
                            try { File.Delete(temp); } catch { }
                            return false;
                        }
                        if (total < 5 * 1024 * 1024)
                        {
                            error = "файл слишком маленький (" + total + " байт)";
                            try { File.Delete(temp); } catch { }
                            return false;
                        }
                    }
                }
                // проверяем, что это PE-файл
                using (var stream = File.OpenRead(temp))
                {
                    int first = stream.ReadByte();
                    int second = stream.ReadByte();
                    if (first != 'M' || second != 'Z')
                    {
                        error = "скачанный файл не является exe";
                        try { File.Delete(temp); } catch { }
                        return false;
                    }
                }
                var expectedSha = FetchExpectedSha();
                if (!HashUtil.Matches(temp, expectedSha))
                {
                    if (!string.IsNullOrEmpty(expectedSha))
                    {
                        error = "SHA-256 не совпал — файл не установлен";
                        try { File.Delete(temp); } catch { }
                        return false;
                    }
                    _log.Warn("tg-ws-proxy: GitHub не отдал SHA-256 — проверены только размер и заголовок PE");
                }
                if (File.Exists(target)) File.Delete(target);
                File.Move(temp, target);
                _cfg.TgExe = target;
                _log.Info("tg-ws-proxy скачан: " + target + " (" + (new FileInfo(target).Length / (1024 * 1024)) + " МБ)");
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                try { if (File.Exists(temp)) File.Delete(temp); } catch { }
                return false;
            }
        }


        /// <summary>Запустить прокси и подождать ссылку (или готовность порта).</summary>
        public bool Start(out string error)
        {
            error = "";
            if (!Configured)
            {
                error = "не указан путь к TgWsProxy_windows.exe";
                return false;
            }
            if (Running)
            {
                TryReadLinkFromConfig();
                return true;
            }
            var previousLink = _cfg.TgLink;
            try
            {
                _cfg.TgLink = "";
                var info = new ProcessStartInfo
                {
                    FileName = _cfg.TgExe,
                    Arguments = (_cfg.TgArgs ?? "").Trim(),
                    WorkingDirectory = Path.GetDirectoryName(_cfg.TgExe),
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                var process = new Process { StartInfo = info, EnableRaisingEvents = true };
                process.OutputDataReceived += delegate (object sender, DataReceivedEventArgs e) { Capture(e.Data); };
                process.ErrorDataReceived += delegate (object sender, DataReceivedEventArgs e) { Capture(e.Data); };
                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                lock (_gate) { _process = process; }
                for (int i = 0; i < 20; i++)
                {
                    Thread.Sleep(250);
                    if (process.HasExited)
                    {
                        error = "процесс завершился (код " + process.ExitCode + ")";
                        _cfg.TgLink = previousLink;
                        lock (_gate) { _process = null; }
                        try { process.Dispose(); } catch { }
                        return false;
                    }
                    if (!string.IsNullOrEmpty(Link)) break;
                    if (PortOpen() && TryReadLinkFromConfig()) break;
                }
                if (string.IsNullOrEmpty(Link)) TryReadLinkFromConfig();
                _log.Info("tg-ws-proxy запущен" + (string.IsNullOrEmpty(Link) ? " (ссылка не найдена)" : ", ссылка получена"));
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                _cfg.TgLink = previousLink;
                return false;
            }
        }

        public void Stop()
        {
            lock (_gate)
            {
                if (_process != null)
                {
                    try { if (!_process.HasExited) _process.Kill(); } catch { }
                    try { _process.Dispose(); } catch { }
                    _process = null;
                }
            }
            foreach (var process in Process.GetProcessesByName("TgWsProxy_windows"))
            {
                try { process.Kill(); } catch { }
                try { process.Dispose(); } catch { }
            }
            _log.Info("tg-ws-proxy остановлен");
        }

        public void Toggle()
        {
            if (Running)
            {
                Stop();
                return;
            }
            if (!Configured)
            {
                _log.Warn("tg-ws-proxy не настроен: скачайте его в разделе VPN или укажите путь в настройках");
                return;
            }
            string error;
            if (!Start(out error)) _log.Error("tg-ws-proxy не запущен: " + error);
        }

        /// <summary>Открыть ссылку в Telegram.</summary>
        public bool OpenInTelegram()
        {
            var link = Link;
            if (string.IsNullOrEmpty(link))
            {
                _log.Warn("Ссылка tg:// ещё не получена: скопируйте её из окна tg-ws-proxy и вставьте в настройках");
                return false;
            }
            try
            {
                Process.Start(new ProcessStartInfo(link) { UseShellExecute = true });
                _log.Info("Открываю ссылку Telegram");
                return true;
            }
            catch (Exception ex)
            {
                _log.Error("Не удалось открыть ссылку Telegram: " + ex.Message);
                return false;
            }
        }

        /// <summary>
        /// Ссылка tg:// из конфига tg-ws-proxy (%APPDATA%\TgWsProxy\config.json):
        /// secret в MTProto-прокси — это "dd" + 32 hex-символа.
        /// </summary>
        public bool TryReadLinkFromConfig()
        {
            var link = ReadLinkFromConfig();
            if (!string.IsNullOrEmpty(link))
            {
                if (!string.Equals(_cfg.TgLink, link, StringComparison.Ordinal))
                {
                    _cfg.TgLink = link;
                    _log.Info("Ссылка Telegram получена из конфига tg-ws-proxy: " + link);
                    if (_save != null) _save();
                }
                return true;
            }
            var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "TgWsProxy");
            _log.Info("tg-ws-proxy: ссылка не найдена в " + folder + " (config.json: " + File.Exists(Path.Combine(folder, "config.json")) + ")");
            return false;
        }

        /// <summary>Собрать ссылку из %APPDATA%\TgWsProxy\config.json или proxy.log.</summary>
        public static string ReadLinkFromConfig()
        {
            try
            {
                var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "TgWsProxy");
                var config = Path.Combine(root, "config.json");
                if (File.Exists(config))
                {
                    var text = File.ReadAllText(config, Encoding.UTF8);
                    var portMatch = Regex.Match(text, "\"port\"\\s*:\\s*(\\d{2,5})");
                    var secretMatch = Regex.Match(text, "\"secret\"\\s*:\\s*\"([0-9a-fA-F]{16,64})\"");
                    if (secretMatch.Success)
                    {
                        var port = portMatch.Success ? portMatch.Groups[1].Value : "1443";
                        var secret = secretMatch.Groups[1].Value.ToLowerInvariant();
                        if (!secret.StartsWith("dd", StringComparison.OrdinalIgnoreCase)) secret = "dd" + secret;
                        return "tg://proxy?server=127.0.0.1&port=" + port + "&secret=" + secret;
                    }
                }
                var log = Path.Combine(root, "proxy.log");
                if (File.Exists(log))
                {
                    var tail = File.ReadAllLines(log, Encoding.UTF8);
                    for (int i = tail.Length - 1; i >= 0 && i > tail.Length - 400; i--)
                    {
                        var match = Regex.Match(tail[i], "tg://proxy\\?[^\\s\"']+");
                        if (match.Success) return match.Value;
                    }
                }
            }
            catch
            {
            }
            return "";
        }

        public string LastOutput()
        {
            lock (_gate)
            {
                return string.Join("\r\n", _output.ToArray());
            }
        }

        private void Capture(string line)
        {
            if (line == null) return;
            var text = line.Trim();
            if (text.Length == 0) return;
            lock (_gate)
            {
                _output.Add(text);
                while (_output.Count > 40) _output.RemoveAt(0);
            }
            var match = Regex.Match(text, "tg://proxy\\?[^\\s\"']+");
            if (match.Success)
            {
                _cfg.TgLink = match.Value;
                _log.Info("Ссылка Telegram получена: " + match.Value);
                if (_save != null) _save();
            }
            try
            {
                var path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "data", "tg-ws-proxy.log");
                var info = new FileInfo(path);
                if (info.Exists && info.Length > 512 * 1024) File.Delete(path);
                File.AppendAllText(path,
                    DateTime.Now.ToString("HH:mm:ss") + " " + text + "\r\n", new UTF8Encoding(false));
            }
            catch
            {
            }
        }

        private bool PortOpen()
        {
            try
            {
                using (var client = new System.Net.Sockets.TcpClient())
                {
                    var task = client.ConnectAsync("127.0.0.1", Port);
                    if (!task.Wait(300)) return false;
                    return client.Connected;
                }
            }
            catch
            {
                return false;
            }
        }
    }
}
