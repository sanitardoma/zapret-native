using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;

namespace ZapretNative
{
    /// <summary>Управление zapret: поиск установки, пресеты и запуск одного winws.</summary>
    public sealed class ZapretEngine
    {
        private readonly AppConfig _cfg;
        private readonly Journal _log;
        private readonly object _gate = new object();
        private int _pid;
        private bool _statusCache;
        private DateTime _statusAt = DateTime.MinValue;
        private volatile bool _wasStarted;
        private Process _direct;
        private readonly Queue<string> _output = new Queue<string>();
        private readonly object _outputGate = new object();

        public ZapretEngine(AppConfig cfg, Journal log)
        {
            _cfg = cfg;
            _log = log;
            _pid = 0;
        }

        public string Dir
        {
            get { return _cfg.ZapretDir == null ? "" : _cfg.ZapretDir; }
        }

        public string Winws2
        {
            get { return Path.Combine(Dir, "bin", "winws2.exe"); }
        }

        public string Winws1
        {
            get { return Path.Combine(Dir, "bin", "winws.exe"); }
        }

        public bool Installed
        {
            get { return Dir.Length > 0 && Directory.Exists(Dir) && (File.Exists(Winws2) || File.Exists(Winws1)); }
        }

        public bool HasWinDivert
        {
            get { return Dir.Length > 0 && File.Exists(Path.Combine(Dir, "bin", "WinDivert.dll")); }
        }

        public string ActivePreset
        {
            get { return _cfg.Preset; }
            set { _cfg.Preset = value; }
        }

        /// <summary>Командная строка последнего запуска winws2 (для диагностики).</summary>
        public string LastCommandLine { get; private set; }

        /// <summary>Последние строки вывода winws2.</summary>
        public string LastOutput()
        {
            lock (_outputGate) return string.Join("\r\n", _output.ToArray());
        }

        /// <summary>Обход запущен этой программой (значит его падение — наша забота).</summary>
        public bool WasStarted
        {
            get { return _wasStarted; }
        }

        public int Pid
        {
            get { lock (_gate) { return _pid; } }
        }

        /// <summary>Пресеты = .bat в папке zapret, кроме служебного service.bat.</summary>
        public List<string> ScanPresets()
        {
            var result = new List<string>();
            try
            {
                if (Dir.Length == 0 || !Directory.Exists(Dir)) return result;
                foreach (var file in Directory.GetFiles(Dir, "*.bat"))
                {
                    var name = Path.GetFileName(file);
                    if (string.Equals(name, "service.bat", StringComparison.OrdinalIgnoreCase)) continue;
                    result.Add(name);
                }
                result.Sort(StringComparer.OrdinalIgnoreCase);
            }
            catch
            {
            }
            return result;
        }

        public bool Running
        {
            get
            {
                var now = DateTime.UtcNow;
                if ((now - _statusAt).TotalMilliseconds < 2000) return _statusCache;
                _statusCache = ComputeRunning();
                _statusAt = now;
                return _statusCache;
            }
        }

        /// <summary>Сбросить кэш состояния после запуска или остановки.</summary>
        public void InvalidateStatus()
        {
            _statusAt = DateTime.MinValue;
        }

        private bool ComputeRunning()
        {
            int pid = Pid;
            if (pid > 0)
            {
                try
                {
                    var process = Process.GetProcessById(pid);
                    if (!process.HasExited) return true;
                }
                catch
                {
                }
            }
            var own = OwnWinws();
            bool any = own.Count > 0;
            foreach (var process in own)
            {
                try { process.Dispose(); } catch { }
            }
            return any;
        }

        private List<Process> OwnWinws()
        {
            var result = new List<Process>();
            if (Dir.Length == 0) return result;
            string root;
            try
            {
                root = Path.GetFullPath(Dir).TrimEnd('\\') + "\\";
            }
            catch
            {
                return result;
            }
            foreach (var name in new string[] { "winws2", "winws" })
            {
                Process[] found;
                try { found = Process.GetProcessesByName(name); }
                catch { continue; }
                foreach (var process in found)
                {
                    try
                    {
                        var path = process.MainModule.FileName;
                        if (path != null && Path.GetFullPath(path).StartsWith(root, StringComparison.OrdinalIgnoreCase))
                        {
                            result.Add(process);
                            continue;
                        }
                    }
                    catch
                    {
                    }
                    try { process.Dispose(); }
                    catch { }
                }
            }
            return result;
        }

        /// <summary>Чужие winws (не из папки zapret): их программа не запускает и не останавливает.</summary>
        public int ForeignCount()
        {
            int count = 0;
            foreach (var name in new string[] { "winws2", "winws" })
            {
                Process[] found;
                try { found = Process.GetProcessesByName(name); }
                catch { continue; }
                foreach (var process in found)
                {
                    bool own = false;
                    bool known = false;
                    try
                    {
                        var path = process.MainModule.FileName;
                        if (path != null && Dir.Length > 0)
                        {
                            var root = Path.GetFullPath(Dir).TrimEnd('\\') + "\\";
                            own = Path.GetFullPath(path).StartsWith(root, StringComparison.OrdinalIgnoreCase);
                            known = true;
                        }
                    }
                    catch
                    {
                        // Без прав путь чужого процесса не прочитать: не считаем его
                        // своим, но и чужого не выдумываем.
                    }
                    if (known && !own) count++;
                    try { process.Dispose(); }
                    catch { }
                }
            }
            return count;
        }

        /// <summary>Состояние службы драйвера WinDivert: RUNNING, STOPPED, PAUSED или «не установлен».</summary>
        public string DriverState()
        {
            foreach (var service in new string[] { "windivert", "WinDivert" })
            {
                string output;
                if (!ConfigStore.RunTool("sc.exe", "query " + service, out output)) continue;
                // Вывод sc локализован, поэтому ищем само состояние, а не подпись поля.
                if (output.IndexOf("RUNNING", StringComparison.OrdinalIgnoreCase) >= 0) return "RUNNING";
                if (output.IndexOf("STOPPED", StringComparison.OrdinalIgnoreCase) >= 0) return "STOPPED";
                if (output.IndexOf("PAUSED", StringComparison.OrdinalIgnoreCase) >= 0) return "PAUSED";
                return "найден";
            }
            return "не установлен";
        }

        /// <summary>Починить окружение перед повтором запуска: поднять остановленную службу WinDivert.</summary>
        public bool RepairEnvironment(out string info)
        {
            info = "";
            try
            {
                string state = DriverState();
                if (string.Equals(state, "RUNNING", StringComparison.OrdinalIgnoreCase))
                {
                    info = "драйвер уже работает";
                    return true;
                }
                if (state.IndexOf("не установлен", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    info = "драйвер WinDivert не установлен — нужен рабочий архив zapret с driver/";
                    return false;
                }
                string output = "";
                try
                {
                    ConfigStore.RunTool("sc.exe", "start windivert", out output);
                }
                catch (Exception ex)
                {
                    info = "sc start: " + ex.Message;
                }
                for (int i = 0; i < 10; i++)
                {
                    Thread.Sleep(200);
                    if (string.Equals(DriverState(), "RUNNING", StringComparison.OrdinalIgnoreCase))
                    {
                        info = "служба WinDivert запущена";
                        return true;
                    }
                }
                info = "не удалось запустить WinDivert: " + (output ?? "").Trim();
                return false;
            }
            catch (Exception ex)
            {
                info = ex.Message;
                return false;
            }
        }

        /// <summary>Запуск пресета через cmd (как это делает сам zapret: service.bat + winws2).</summary>
        public bool Start(string preset, out string error)
        {
            error = "";
            if (Dir.Length == 0 || !Directory.Exists(Dir))
            {
                error = "Папка zapret не найдена";
                return false;
            }
            if (!ConfigStore.IsSafePath(Dir))
            {
                error = "Путь к zapret содержит недопустимые символы";
                return false;
            }
            if (string.IsNullOrEmpty(preset) || preset.IndexOf('\\') >= 0 || preset.IndexOf('/') >= 0 || !preset.EndsWith(".bat", StringComparison.OrdinalIgnoreCase))
            {
                error = "Недопустимое имя пресета";
                return false;
            }
            var bat = Path.Combine(Dir, preset);
            if (!File.Exists(bat))
            {
                error = "Пресет не найден: " + preset;
                return false;
            }
            if (Running)
            {
                Stop();
            }
            if (_cfg.DirectWinws)
            {
                var parsed = PresetParser.Parse(Dir, preset);
                if (parsed.Ok)
                {
                    var extra = (_cfg.ExtraArgs ?? "").Trim();
                    var args = extra.Length > 0 ? parsed.Args + " " + extra : parsed.Args;
                    LastCommandLine = "\"" + parsed.Exe + "\" " + args;
                    try
                    {
                        File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "data", "winws-command.txt"), LastCommandLine, new UTF8Encoding(false));
                    }
                    catch
                    {
                    }
                    if (StartDirect(parsed.Exe, args, preset, out error)) return true;
                    _log.Warn("Прямой запуск не удался: " + error + " — пробую через .bat");
                    error = "";
                }
                else
                {
                    _log.Warn("Прямой запуск недоступен: " + parsed.Error + " — запускаю через .bat");
                }
            }
            var data = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "data");
            Directory.CreateDirectory(data);
            var wrapper = Path.Combine(data, "start-preset.cmd");
            var text = new StringBuilder();
            text.AppendLine("@echo off");
            text.AppendLine("chcp 65001 >nul");
            text.AppendLine("cd /d \"" + Dir + "\"");
            text.AppendLine("call \"" + bat + "\" <nul");
            // Без BOM: с ним первая строка @echo off превращается в мусор и cmd ругается.
            File.WriteAllText(wrapper, text.ToString(), new UTF8Encoding(false));

            var before = new HashSet<int>();
            foreach (var process in OwnWinws()) before.Add(process.Id);

            Process cmd = null;
            try
            {
                var info = new ProcessStartInfo
                {
                    FileName = Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe",
                    Arguments = "/c \"" + wrapper + "\"",
                    WorkingDirectory = Dir,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                cmd = Process.Start(info);
            }
            catch (Exception ex)
            {
                error = "Не удалось запустить пресет: " + ex.Message;
                return false;
            }

            DateTime? commandExitedAt = null;
            for (int i = 0; i < 48; i++)
            {
                Thread.Sleep(250);
                foreach (var process in OwnWinws())
                {
                    if (!before.Contains(process.Id))
                    {
                        lock (_gate) { _pid = process.Id; }
                        _wasStarted = true;
                        InvalidateStatus();
                        ActivePreset = preset;
                        WaitDriverReady(2500);
                        _log.Info("Обход DPI запущен: " + preset + " (PID " + process.Id + ")");
                        // Старая версия сбрасывала кэш DNS после запуска: иначе клиенты
                        // держат старые адреса и обход для них не действует.
                        string flush;
                        ConfigStore.RunTool("ipconfig.exe", "/flushdns", out flush);
                        CheckEngine.ResetPool();
                        return true;
                    }
                }
                // Пресет запускает winws через start и сразу завершается: если cmd
                // вышел, а winws так и не появился, ждать смысла нет.
                if (cmd != null && cmd.HasExited)
                {
                    if (commandExitedAt == null) commandExitedAt = DateTime.Now;
                    if ((DateTime.Now - commandExitedAt.Value).TotalSeconds > 3)
                    {
                        error = "пресет завершился, winws не появился";
                        break;
                    }
                }
            }
            try { if (cmd != null && !cmd.HasExited) cmd.Kill(); }
            catch { }
            if (string.IsNullOrEmpty(error)) error = "winws не появился за 12 секунд — пресет не сработал";
            _log.Error("Пресет '" + preset + "' не запустил winws (папка " + Dir + "): " + error + "; драйвер WinDivert: " + DriverState());
            return false;
        }

        /// <summary>
        /// Прямой запуск winws2 с разобранными аргументами: перехватываем вывод,
        /// ждём готовности драйвера и знаем точную командную строку.
        /// </summary>
        private bool StartDirect(string exe, string args, string preset, out string error)
        {
            error = "";
            try
            {
                var info = new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = args,
                    // как в .bat: cd /d %BIN%, иначе относительные пути ..\lua\... не находятся
                    WorkingDirectory = Path.Combine(Dir, "bin"),
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                var process = new Process { StartInfo = info, EnableRaisingEvents = true };
                process.OutputDataReceived += delegate (object sender, DataReceivedEventArgs e) { AppendOutput(e.Data); };
                process.ErrorDataReceived += delegate (object sender, DataReceivedEventArgs e) { AppendOutput(e.Data); };
                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                for (int i = 0; i < 48; i++)
                {
                    Thread.Sleep(250);
                    if (process.HasExited)
                    {
                        error = "winws2 завершился (код " + process.ExitCode + ")" + OutputTail();
                        _log.Error("Прямой запуск winws2: " + error);
                        try { process.Dispose(); } catch { }
                        return false;
                    }
                    if (i >= 2 && DriverState() == "RUNNING") break;
                }
                lock (_gate) { _pid = process.Id; _direct = process; }
                _wasStarted = true;
                InvalidateStatus();
                ActivePreset = preset;
                _log.Info("Обход DPI запущен: " + preset + " (PID " + process.Id + ", напрямую)");
                _log.Info("Команда winws2: " + ShortCommand(LastCommandLine));
                FlushDns();
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        /// <summary>Командная строка выбранного пресета без запуска (для диагностики).</summary>
        public string DescribeCommand(string preset)
        {
            var parsed = PresetParser.Parse(Dir, preset);
            if (!parsed.Ok) return "не разобрать: " + parsed.Error;
            var extra = (_cfg.ExtraArgs ?? "").Trim();
            return "\"" + parsed.Exe + "\" " + parsed.Args + (extra.Length > 0 ? " " + extra : "");
        }

        /// <summary>Короткая версия команды для журнала: полная лежит в data\winws-command.txt.</summary>
        private static string ShortCommand(string command)
        {
            if (string.IsNullOrEmpty(command)) return "";
            return command.Length <= 320 ? command : command.Substring(0, 320) + "…";
        }

        private void AppendOutput(string line)
        {
            if (line == null) return;
            lock (_outputGate)
            {
                _output.Enqueue(line);
                while (_output.Count > 40) _output.Dequeue();
            }
            try
            {
                var path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "data", "winws.log");
                var info = new FileInfo(path);
                if (info.Exists && info.Length > 512 * 1024) File.Delete(path);
                File.AppendAllText(path, DateTime.Now.ToString("HH:mm:ss") + " " + line + "\r\n", new UTF8Encoding(false));
            }
            catch
            {
            }
        }

        private string OutputTail()
        {
            var text = LastOutput();
            if (string.IsNullOrEmpty(text)) return "";
            var lines = text.Split('\n');
            int start = Math.Max(0, lines.Length - 3);
            return " · " + string.Join(" | ", lines, start, lines.Length - start).Trim();
        }

        private void WaitDriverReady(int timeoutMs)
        {
            var watch = Stopwatch.StartNew();
            while (watch.ElapsedMilliseconds < timeoutMs)
            {
                if (DriverState() == "RUNNING") return;
                Thread.Sleep(200);
            }
        }

        private void FlushDns()
        {
            string flush;
            ConfigStore.RunTool("ipconfig.exe", "/flushdns", out flush);
            CheckEngine.ResetPool();
        }

        /// <summary>Останавливаем только свой процесс; чужие winws не трогаем.</summary>
        public void Stop()
        {
            int pid = Pid;
            if (pid > 0)
            {
                try
                {
                    var process = Process.GetProcessById(pid);
                    if (!process.HasExited) process.Kill();
                    process.WaitForExit(3000);
                }
                catch
                {
                }
            }
            lock (_gate)
            {
                _pid = 0;
                if (_direct != null)
                {
                    try { _direct.Dispose(); } catch { }
                    _direct = null;
                }
            }
            _wasStarted = false;
            InvalidateStatus();
            foreach (var process in OwnWinws())
            {
                try { process.Kill(); process.WaitForExit(3000); }
                catch { }
            }
            if (_cfg.Preset != null && _cfg.Preset.Length > 0)
            {
                _log.Info("Обход DPI остановлен (" + _cfg.Preset + ")");
            }
            // Выбранный пресет не стираем: иначе после остановки или подбора
            // настройка остаётся пустой и следующее включение падает
            // с «не выбран пресет обхода».
        }

        /// <summary>Сценарии подбирают пресет по имени и меняют флаги обхода.</summary>
        public string PresetForScenario(string scenario)
        {
            var presets = _cfg.Presets != null && _cfg.Presets.Count > 0 ? _cfg.Presets : ScanPresets();
            if (presets.Count == 0) return "";
            if (scenario == "games")
            {
                foreach (var name in presets) if (name.IndexOf("ALT", StringComparison.OrdinalIgnoreCase) >= 0) return name;
            }
            else if (scenario == "stream")
            {
                foreach (var name in presets) if (name.IndexOf("FAKE TLS AUTO", StringComparison.OrdinalIgnoreCase) >= 0) return name;
            }
            else if (scenario == "max")
            {
                foreach (var name in presets) if (name.IndexOf("EXP", StringComparison.OrdinalIgnoreCase) >= 0) return name;
            }
            else if (scenario == "browser")
            {
                foreach (var name in presets) if (name.IndexOf("TLS", StringComparison.OrdinalIgnoreCase) >= 0) return name;
            }
            foreach (var name in presets)
            {
                if (string.Equals(name, "general.bat", StringComparison.OrdinalIgnoreCase)) return name;
            }
            return presets[0];
        }
    }
}
