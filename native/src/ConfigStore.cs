using System;
using System.Collections.Generic;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace ZapretNative
{
    /// <summary>Журнал: последние строки в памяти и хвост файла рядом с программой.</summary>
    public sealed class Journal
    {
        public const int Limit = 800;
        private readonly List<LogLine> _lines = new List<LogLine>();
        private readonly object _gate = new object();
        private readonly object _fileGate = new object();
        private readonly string _path;
        private int _revision;

        public event Action Changed;

        /// <summary>Каждая новая запись: на этом событии держится «чёрный ящик».</summary>
        public event Action<LogLine> LineAdded;

        public Journal(string path)
        {
            _path = path;
        }

        /// <summary>Растёт при каждой новой записи или очистке: экран сравнивает его вместо копирования списка.</summary>
        public int Revision
        {
            get { return _revision; }
        }

        /// <summary>Счётчики за сеанс: сколько предупреждений и ошибок увидел журнал.</summary>
        public int Warnings { get; private set; }

        public int Errors { get; private set; }

        public string FilePath
        {
            get { return _path; }
        }

        public void Add(string level, string text)
        {
            // Одна запись — одна строка файла: переносы внутри текста (вывод
            // winws2, многострочные ошибки) иначе рождают «битые» строки без времени.
            var clean = (text ?? "").Replace("\r\n", " | ").Replace("\n", " | ").Replace("\r", " | ").Trim();
            if (clean.Length > 4000) clean = clean.Substring(0, 4000) + "…";
            var line = new LogLine { At = DateTime.Now, Level = level, Text = clean };
            lock (_gate)
            {
                _lines.Add(line);
                if (_lines.Count > Limit) _lines.RemoveRange(0, _lines.Count - Limit);
                if (level == "warn") Warnings++;
                else if (level == "error") Errors++;
                _revision++;
            }
            var lineHandler = LineAdded;
            if (lineHandler != null)
            {
                try { lineHandler(line); } catch { }
            }
            // Файл пишут несколько потоков (сторож, сеть, проверки): без замка
            // строки могут перемешаться или получить IOException.
            lock (_fileGate)
            {
                try
                {
                    var info = new FileInfo(_path);
                    if (info.Exists && info.Length > 2 * 1024 * 1024)
                    {
                        File.Copy(_path, _path + ".bak", true);
                        File.Delete(_path);
                    }
                    File.AppendAllText(_path, string.Format("{0:yyyy-MM-dd HH:mm:ss} [{1}] {2}\r\n", line.At, level, clean), new UTF8Encoding(false));
                }
                catch
                {
                }
            }
            var handler = Changed;
            if (handler != null) handler();
        }

        public void Info(string text)
        {
            Add("info", text);
        }

        public void Warn(string text)
        {
            Add("warn", text);
        }

        public void Error(string text)
        {
            Add("error", text);
        }

        public List<LogLine> Snapshot()
        {
            lock (_gate)
            {
                return new List<LogLine>(_lines);
            }
        }

        public void Clear()
        {
            _revision++;
            lock (_gate)
            {
                _lines.Clear();
            }
            try
            {
                if (File.Exists(_path)) File.Delete(_path);
            }
            catch
            {
            }
            var handler = Changed;
            if (handler != null) handler();
        }
    }

    /// <summary>Загрузка и сохранение config.json рядом с exe; первый запуск переносит настройки прежней версии.</summary>
    public sealed class ConfigStore
    {
        public readonly string BaseDir;
        public readonly string ConfigPath;
        public readonly string DataDir;
        public readonly string LogPath;
        private readonly object _saveGate = new object();

        public ConfigStore()
        {
            BaseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
            ConfigPath = Path.Combine(BaseDir, "config.json");
            DataDir = Path.Combine(BaseDir, "data");
            LogPath = Path.Combine(DataDir, "zapret-native.log");
            Directory.CreateDirectory(DataDir);
        }

        public AppConfig Load()
        {
            if (File.Exists(ConfigPath))
            {
                try
                {
                    var text = File.ReadAllText(ConfigPath, Encoding.UTF8);
                    var cfg = new JavaScriptSerializer().Deserialize<AppConfig>(text);
                    if (cfg != null)
                    {
                        if (cfg.Presets == null) cfg.Presets = new List<string>();
                        if (cfg.Targets == null) cfg.Targets = new List<TargetDef>();
                        if (cfg.Profiles == null) cfg.Profiles = new Dictionary<string, bool>();
                        if (cfg.Servers == null) cfg.Servers = new List<ServerDef>();
                        if (string.IsNullOrEmpty(cfg.Mode)) cfg.Mode = "dpi";
                        if (string.IsNullOrEmpty(cfg.Theme)) cfg.Theme = "dark";
                        if (cfg.IncyPort == 0) cfg.IncyPort = 10808;
                        if (cfg.ScanCandidates < 0) cfg.ScanCandidates = 0;
                        if (cfg.ScanBudgetSeconds < 60) cfg.ScanBudgetSeconds = 600;
                        if (string.IsNullOrEmpty(cfg.SpeedTestUrl)) cfg.SpeedTestUrl = "https://speed.cloudflare.com/__down?bytes=8000000";
                        if (cfg.SpeedTestBytes < 512 * 1024) cfg.SpeedTestBytes = 8000000;
                        if (cfg.WindowWidth < 900) cfg.WindowWidth = 1180;
                        if (cfg.WindowHeight < 600) cfg.WindowHeight = 780;
                        if (cfg.CheckTimeoutSeconds < 3) cfg.CheckTimeoutSeconds = 6;
                        if (cfg.CheckTimeoutSeconds > 30) cfg.CheckTimeoutSeconds = 30;
                        if (cfg.CheckAttempts < 1) cfg.CheckAttempts = 2;
                        if (cfg.CheckAttempts > 5) cfg.CheckAttempts = 5;
                        if (cfg.WatchdogRestarts < 0) cfg.WatchdogRestarts = 3;
                        if (cfg.WatchdogRestarts > 20) cfg.WatchdogRestarts = 20;
                        if (cfg.ScanHistory == null) cfg.ScanHistory = new List<ScanHistoryEntry>();
                        // миграция схемы: в версии 3 появились профили сетей (по умолчанию включены)
                        // миграция схемы: в версии 4 секреты шифруются, появились откат,
                        // античит-пауза, свои горячие клавиши и история скорости
                        if (cfg.ConfigVersion < 4)
                        {
                            cfg.ConfigVersion = 4;
                            if (cfg.SpeedHistory == null) cfg.SpeedHistory = new List<SpeedSample>();
                            if (string.IsNullOrEmpty(cfg.HotkeyBypass)) cfg.HotkeyBypass = "Z";
                            if (string.IsNullOrEmpty(cfg.HotkeyVpn)) cfg.HotkeyVpn = "V";
                            if (string.IsNullOrEmpty(cfg.HotkeyDiscord)) cfg.HotkeyDiscord = "D";
                            if (cfg.AntiCheatList == null) cfg.AntiCheatList = "FACEITClient,faceitservice,vgtray,vgc,EasyAntiCheat,BEService,vanguard";
                        if (string.IsNullOrEmpty(cfg.Lang)) cfg.Lang = "ru";
                        if (cfg.TgArgs == null) cfg.TgArgs = "";
                        if (cfg.TgLink == null) cfg.TgLink = "";
                        if (cfg.TgPort <= 0) cfg.TgPort = 1443;
                            if (!string.IsNullOrEmpty(cfg.LanProxyPassword) && string.IsNullOrEmpty(cfg.LanProxyPasswordEnc))
                            {
                                cfg.LanProxyPasswordEnc = Secrets.Protect(cfg.LanProxyPassword);
                                cfg.LanProxyPassword = "";
                            }
                        }
                        if (cfg.ConfigVersion < 3)                        {
                            cfg.ConfigVersion = 3;
                            if (cfg.NetworkPresets == null || cfg.NetworkPresets.Count == 0) cfg.NetProfilesEnabled = true;
                        }
                        if (string.IsNullOrEmpty(cfg.TlsMode)) cfg.TlsMode = "12";
                        if (string.IsNullOrEmpty(cfg.ExtraArgs)) cfg.ExtraArgs = "";
                        if (cfg.SpeedWatchMinutes < 1) cfg.SpeedWatchMinutes = 10;
                        if (cfg.SpeedWatchMinutes > 240) cfg.SpeedWatchMinutes = 240;
                        if (cfg.SpeedWatchMinMbps < 1) cfg.SpeedWatchMinMbps = 5;
                        if (cfg.NetworkPresets == null) cfg.NetworkPresets = new Dictionary<string, string>();
                        if (cfg.FingerprintPresets == null) cfg.FingerprintPresets = new Dictionary<string, string>();
                        if (cfg.HourPresets == null) cfg.HourPresets = new Dictionary<string, string>();
                        if (cfg.UpdateManifestUrl == null) cfg.UpdateManifestUrl = "";
                        if (cfg.ScanRuns < 1 || cfg.ScanRuns > 3) cfg.ScanRuns = 2;
                        if (cfg.LastStability < 0 || cfg.LastStability > 1) cfg.LastStability = 0;
                        if (string.IsNullOrEmpty(cfg.ScheduleOn)) cfg.ScheduleOn = "08:00";
                        if (string.IsNullOrEmpty(cfg.ScheduleOff)) cfg.ScheduleOff = "23:30";
                        if (cfg.LanProxyPort < 1024) cfg.LanProxyPort = 10809;
                        if (string.IsNullOrEmpty(cfg.LanProxyUser)) cfg.LanProxyUser = "zapret";
                        if (cfg.ZapretLatestVersion == null) cfg.ZapretLatestVersion = "";
                        if (cfg.SpeedHistory == null) cfg.SpeedHistory = new List<SpeedSample>();
                        if (cfg.SpeedHistory.Count > 48) cfg.SpeedHistory.RemoveRange(48, cfg.SpeedHistory.Count - 48);
                        if (cfg.HotkeyBypass == null) cfg.HotkeyBypass = "Z";
                        if (cfg.HotkeyVpn == null) cfg.HotkeyVpn = "V";
                        if (cfg.HotkeyDiscord == null) cfg.HotkeyDiscord = "D";
                        if (cfg.AntiCheatList == null) cfg.AntiCheatList = "FACEITClient,faceitservice,vgtray,vgc,EasyAntiCheat,BEService,vanguard";
                        if (string.IsNullOrEmpty(cfg.Lang)) cfg.Lang = "ru";
                        if (cfg.TgArgs == null) cfg.TgArgs = "";
                        if (cfg.TgLink == null) cfg.TgLink = "";
                        if (cfg.TgPort <= 0) cfg.TgPort = 1443;                        return cfg;
                    }
                }
                catch
                {
                }
            }
            var seeded = Seed();
            Save(seeded);
            return seeded;
        }

        /// <summary>Первый запуск: берём пути, пресеты и цели из config.json прежней версии рядом.</summary>
        private AppConfig Seed()
        {
            var cfg = AppConfig.Defaults();
            try
            {
                var parent = Path.GetDirectoryName(BaseDir);
                if (parent == null) return cfg;
                var legacy = Path.Combine(parent, "config.json");
                if (!File.Exists(legacy)) return cfg;
                var map = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(legacy, Encoding.UTF8));
                if (map == null) return cfg;
                cfg.ZapretDir = Text(map, "zapretDir", cfg.ZapretDir);
                cfg.IncyExe = Text(map, "incyExe", cfg.IncyExe);
                cfg.IncyPort = Int(map, "incyProxyPort", cfg.IncyPort);
                cfg.TgExe = Text(map, "tgProxyExe", "");
                cfg.TgPort = Int(map, "tgProxyPort", 0);
                cfg.TgEnabled = Bool(map, "tgProxyEnabled", false);
                cfg.RuDirect = Bool(map, "ruDirect", true);
                cfg.StartMinimized = Bool(map, "startMinimized", false);
                cfg.AutoScan = Bool(map, "autoScanPresets", true);
                // по умолчанию проверяем все пресеты, а не три из старой версии
                cfg.ScanCandidates = 0;
                cfg.ScanBudgetSeconds = Int(map, "scanBudgetSec", cfg.ScanBudgetSeconds);
                cfg.SpeedTestUrl = Text(map, "speedTestUrl", cfg.SpeedTestUrl);
                cfg.SpeedTestBytes = Int(map, "scanSpeedBytes", cfg.SpeedTestBytes);
                if (cfg.ScanCandidates < 0) cfg.ScanCandidates = 0;
                if (cfg.ScanBudgetSeconds < 60) cfg.ScanBudgetSeconds = 600;
                if (cfg.SpeedTestBytes < 512 * 1024) cfg.SpeedTestBytes = 8000000;
                cfg.Theme = Text(map, "theme", "dark");
                var presets = List(map, "presets");
                if (presets.Count > 0)
                {
                    cfg.Presets.Clear();
                    foreach (var item in presets) cfg.Presets.Add(Convert.ToString(item));
                }
                var targets = map.ContainsKey("targets") ? map["targets"] as object[] : null;
                if (targets != null && targets.Length > 0)
                {
                    cfg.Targets.Clear();
                    foreach (var raw in targets)
                    {
                        var row = raw as Dictionary<string, object>;
                        if (row == null) continue;
                        cfg.Targets.Add(new TargetDef { Name = Text(row, "name", "Цель"), Url = Text(row, "url", ""), Kind = "http" });
                    }
                }
            }
            catch
            {
            }
            return cfg;
        }

        private static string Text(Dictionary<string, object> map, string key, string fallback)
        {
            object value;
            if (map.TryGetValue(key, out value) && value != null)
            {
                var text = Convert.ToString(value);
                if (!string.IsNullOrEmpty(text)) return text;
            }
            return fallback;
        }

        private static int Int(Dictionary<string, object> map, string key, int fallback)
        {
            object value;
            if (map.TryGetValue(key, out value) && value != null)
            {
                try { return Convert.ToInt32(value); } catch { return fallback; }
            }
            return fallback;
        }

        private static bool Bool(Dictionary<string, object> map, string key, bool fallback)
        {
            object value;
            if (map.TryGetValue(key, out value) && value != null)
            {
                try { return Convert.ToBoolean(value); } catch { return fallback; }
            }
            return fallback;
        }

        private static List<object> List(Dictionary<string, object> map, string key)
        {
            object value;
            if (map.TryGetValue(key, out value) && value != null)
            {
                var array = value as object[];
                if (array != null) return new List<object>(array);
            }
            return new List<object>();
        }

        /// <summary>Сохраняет конфиг; false — если запись не удалась (файл занят, нет места).</summary>
        /// <summary>Привести значения конфига к допустимым: битые числа и пути не должны ломать запуск.</summary>
        public static bool Normalize(AppConfig cfg)
        {
            bool changed = false;
            int value;

            value = cfg.CheckTimeoutSeconds < 1 ? 1 : (cfg.CheckTimeoutSeconds > 60 ? 60 : cfg.CheckTimeoutSeconds);
            if (value != cfg.CheckTimeoutSeconds) { cfg.CheckTimeoutSeconds = value; changed = true; }

            value = cfg.SpeedTestBytes < 100000 ? 100000 : (cfg.SpeedTestBytes > 10000000 ? 10000000 : cfg.SpeedTestBytes);
            if (value != cfg.SpeedTestBytes) { cfg.SpeedTestBytes = value; changed = true; }

            value = cfg.SpeedWatchMinutes < 1 ? 1 : (cfg.SpeedWatchMinutes > 1440 ? 1440 : cfg.SpeedWatchMinutes);
            if (value != cfg.SpeedWatchMinutes) { cfg.SpeedWatchMinutes = value; changed = true; }

            value = cfg.SpeedWatchMinMbps < 0 ? 0 : (cfg.SpeedWatchMinMbps > 10000 ? 10000 : cfg.SpeedWatchMinMbps);
            if (value != cfg.SpeedWatchMinMbps) { cfg.SpeedWatchMinMbps = value; changed = true; }

            value = cfg.WatchdogRestarts < 0 ? 0 : (cfg.WatchdogRestarts > 10 ? 10 : cfg.WatchdogRestarts);
            if (value != cfg.WatchdogRestarts) { cfg.WatchdogRestarts = value; changed = true; }

            value = cfg.IncyPort < 1 ? 10808 : (cfg.IncyPort > 65535 ? 10808 : cfg.IncyPort);
            if (value != cfg.IncyPort) { cfg.IncyPort = value; changed = true; }

            value = cfg.LanProxyPort < 1 ? 10809 : (cfg.LanProxyPort > 65535 ? 10809 : cfg.LanProxyPort);
            if (value != cfg.LanProxyPort) { cfg.LanProxyPort = value; changed = true; }

            value = cfg.Mtu;
            if (value != 0 && (value < 576 || value > 1500))
            {
                cfg.Mtu = value < 576 ? 576 : 1500;
                changed = true;
            }

            value = cfg.WindowWidth < 1000 ? 1180 : (cfg.WindowWidth > 4000 ? 4000 : cfg.WindowWidth);
            if (value != cfg.WindowWidth) { cfg.WindowWidth = value; changed = true; }

            value = cfg.WindowHeight < 660 ? 780 : (cfg.WindowHeight > 3000 ? 3000 : cfg.WindowHeight);
            if (value != cfg.WindowHeight) { cfg.WindowHeight = value; changed = true; }

            if (cfg.Theme != "dark" && cfg.Theme != "light") { cfg.Theme = "dark"; changed = true; }
            if (cfg.Lang != "ru" && cfg.Lang != "en") { cfg.Lang = "ru"; changed = true; }
            if (cfg.Scenario != "auto" && cfg.Scenario != "games" && cfg.Scenario != "stream"
                && cfg.Scenario != "max" && cfg.Scenario != "browser")
            {
                cfg.Scenario = "auto";
                changed = true;
            }
            if (cfg.BrowserVpnMode != BrowserProxy.ModeOff && cfg.BrowserVpnMode != BrowserProxy.ModeSelected
                && cfg.BrowserVpnMode != BrowserProxy.ModeAll)
            {
                cfg.BrowserVpnMode = BrowserProxy.ModeOff;
                changed = true;
            }
            if (!string.IsNullOrEmpty(cfg.Preset)
                && (cfg.Preset.IndexOf('\\') >= 0 || cfg.Preset.IndexOf('/') >= 0 || cfg.Preset.IndexOf("..") >= 0))
            {
                cfg.Preset = "";
                changed = true;
            }
            if (cfg.ZapretDir != null && cfg.ZapretDir.Length > 0 && cfg.ZapretDir.EndsWith("\\"))
            {
                cfg.ZapretDir = cfg.ZapretDir.TrimEnd('\\');
                changed = true;
            }
            return changed;
        }

        public bool Save(AppConfig cfg)
        {
            lock (_saveGate)
            {
                return SaveCore(cfg);
            }
        }

        private bool SaveCore(AppConfig cfg)
        {
            try
            {
                var json = Pretty(new JavaScriptSerializer().Serialize(cfg));
                var tmp = ConfigPath + ".tmp";
                File.WriteAllText(tmp, json, new UTF8Encoding(false));
                if (File.Exists(ConfigPath)) File.Copy(ConfigPath, ConfigPath + ".bak", true);
                File.Copy(tmp, ConfigPath, true);
                File.Delete(tmp);
                return true;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>Читаемый JSON с отступами: конфиг часто открывают и правят руками.</summary>
        private static string Pretty(string json)
        {
            var sb = new StringBuilder(json.Length + json.Length / 2);
            int depth = 0;
            bool inString = false;
            bool escaped = false;
            for (int i = 0; i < json.Length; i++)
            {
                char c = json[i];
                if (inString)
                {
                    sb.Append(c);
                    if (escaped) escaped = false;
                    else if (c == '\\') escaped = true;
                    else if (c == '"') inString = false;
                    continue;
                }
                switch (c)
                {
                    case '"':
                        inString = true;
                        sb.Append(c);
                        break;
                    case '{':
                    case '[':
                        sb.Append(c);
                        depth++;
                        sb.Append("\r\n").Append(new string(' ', depth * 2));
                        break;
                    case '}':
                    case ']':
                        depth--;
                        sb.Append("\r\n").Append(new string(' ', depth * 2)).Append(c);
                        break;
                    case ',':
                        sb.Append(c).Append("\r\n").Append(new string(' ', depth * 2));
                        break;
                    case ':':
                        sb.Append(": ");
                        break;
                    default:
                        sb.Append(c);
                        break;
                }
            }
            return sb.ToString();
        }

        public const string TaskName = "ZapretNative";

        /// <summary>
        /// Автозапуск. Сначала задача планировщика с «наивысшими правами»: тогда
        /// при входе в систему обход поднимается без запроса UAC. Если задачу
        /// создать не удалось, остаётся HKCU\...\Run (запуск без прав).
        /// </summary>
        /// <summary>
        /// Автозапуск: задача планировщика с наивысшими правами (при входе или при
        /// загрузке — до входа в систему) либо ключ Run без прав, если задача не создалась.
        /// </summary>
        public static bool ApplyAutostart(bool enabled, string exePath, bool boot)
        {
            if (!IsSafePath(exePath)) return false;
            if (enabled)
            {
                if (CreateTask(TaskName, exePath, boot))
                {
                    RemoveRunKey();
                    return true;
                }
                WriteRunKey(exePath);
                return false;
            }
            DeleteTask(TaskName);
            RemoveRunKey();
            return true;
        }

        /// <summary>Сторожевая задача: раз в 5 минут проверяет, что программа запущена.</summary>
        public static bool ApplyWatchdogTask(bool enabled, string exePath)
        {
            if (!IsSafePath(exePath)) return false;
            var name = TaskName + ".Ensure";
            if (!enabled)
            {
                DeleteTask(name);
                return true;
            }
            var args = "/Create /F /SC MINUTE /MO 5 /RL HIGHEST /TN \"" + name + "\" /TR \"\\\"" + exePath + "\\\" --ensure\"";
            string output;
            return RunTool("schtasks.exe", args, out output);
        }

        public static bool WatchdogTaskExists()
        {
            string output;
            return RunTool("schtasks.exe", "/Query /TN \"" + TaskName + ".Ensure\"", out output);
        }

        /// <summary>Что реально включено: задача, ключ Run или ничего.</summary>
        public static string AutostartMode()
        {
            if (TaskExists()) return "task";
            if (RunKeyExists()) return "run";
            return "none";
        }

        /// <summary>Задача запускается при загрузке (до входа), а не при входе.</summary>
        public static bool AutostartAtBoot()
        {
            string output;
            if (!RunTool("schtasks.exe", "/Query /TN \"" + TaskName + "\" /XML", out output)) return false;
            return output.IndexOf("<BootTrigger>", StringComparison.OrdinalIgnoreCase) >= 0;
        }


        /// <summary>Где сейчас зарегистрирован автозапуск: ключ Run или задача планировщика.</summary>
        public static string AutostartTarget()
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(
                    @"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", false))
                {
                    if (key != null)
                    {
                        string value = Convert.ToString(key.GetValue(TaskName, ""));
                        if (!string.IsNullOrEmpty(value)) return value;
                    }
                }
            }
            catch { }
            string output;
            if (RunTool("schtasks.exe", "/Query /TN \"" + TaskName + "\" /XML", out output))
            {
                var match = Regex.Match(output, @"<Command>(.*?)</Command>",
                    RegexOptions.IgnoreCase | RegexOptions.Singleline);
                if (match.Success) return match.Groups[1].Value.Trim();
            }
            return "";
        }

        /// <summary>Переписать автозапуск на текущий путь (после переноса папки).</summary>
        public static bool RepairAutostart(string exePath, out string info)
        {
            string mode = AutostartMode();
            if (mode == "none")
            {
                info = "автозапуск выключен";
                return true;
            }
            bool boot = AutostartAtBoot();
            bool ok = ApplyAutostart(true, exePath, boot);
            info = ok ? "автозапуск обновлён на текущий путь" : "не удалось обновить автозапуск";
            return ok;
        }
        public static bool AutostartEnabled()
        {
            return AutostartMode() != "none";
        }

        private static bool CreateTask(string name, string exePath, bool boot)
        {
            string result;
            var schedule = boot
                ? "/SC ONSTART /RL HIGHEST /DELAY 0000:30"
                : "/SC ONLOGON /RL HIGHEST";
            var args = "/Create /F " + schedule + " /TN \"" + name + "\" /TR \"\\\"" + exePath + "\\\" --minimized\"";
            if (RunTool("schtasks.exe", args, out result))
            {
                RunTool("schtasks.exe", "/Run /TN \"" + name + "\"", out result);
                return true;
            }
            return false;
        }

        private static void DeleteTask(string name)
        {
            string result;
            RunTool("schtasks.exe", "/Delete /F /TN \"" + name + "\"", out result);
        }

        private static bool TaskExists()
        {
            string result;
            return RunTool("schtasks.exe", "/Query /TN \"" + TaskName + "\"", out result);
        }

        private static bool CreateLogonTask(string exePath)
        {
            string result;
            // /RL HIGHEST — запуск с правами администратора без UAC;
            // /F перезаписывает существующую задачу.
            var args = "/Create /F /SC ONLOGON /RL HIGHEST /TN \"" + TaskName + "\" /TR \"\\\"" + exePath + "\\\" --minimized\"";
            if (RunTool("schtasks.exe", args, out result))
            {
                RunTool("schtasks.exe", "/Run /TN \"" + TaskName + "\"", out result);
                return true;
            }
            return false;
        }

        private static void DeleteLogonTask()
        {
            string result;
            RunTool("schtasks.exe", "/Delete /F /TN \"" + TaskName + "\"", out result);
        }

        private static bool LogonTaskExists()
        {
            string result;
            return RunTool("schtasks.exe", "/Query /TN \"" + TaskName + "\"", out result);
        }

        private static void WriteRunKey(string exePath)
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", true))
                {
                    if (key == null) return;
                    key.SetValue(TaskName, "\"" + exePath + "\" --minimized", RegistryValueKind.String);
                }
            }
            catch
            {
            }
        }

        private static void RemoveRunKey()
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", true))
                {
                    if (key != null && key.GetValue(TaskName) != null) key.DeleteValue(TaskName, false);
                }
            }
            catch
            {
            }
        }

        private static bool RunKeyExists()
        {
            try
            {
                using (var key = Registry.CurrentUser.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", false))
                {
                    return key != null && key.GetValue(TaskName) != null;
                }
            }
            catch
            {
                return false;
            }
        }

        /// <summary>Запуск консольной утилиты без окна; true, если код возврата 0.</summary>
        public static bool RunTool(string file, string args, out string output)
        {
            output = "";
            try
            {
                var info = new ProcessStartInfo
                {
                    FileName = file,
                    Arguments = args,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                using (var process = Process.Start(info))
                {
                    if (process == null) return false;
                    // оба потока читаем параллельно: последовательное чтение может
                    // заблокироваться, если дочерний процесс зальёт stderr
                    var outTask = process.StandardOutput.ReadToEndAsync();
                    var errTask = process.StandardError.ReadToEndAsync();
                    if (!process.WaitForExit(8000))
                    {
                        try { process.Kill(); } catch { }
                        return false;
                    }
                    output = outTask.Result + errTask.Result;
                    return process.ExitCode == 0;
                }
            }
            catch (Exception ex)
            {
                output = ex.Message;
                return false;
            }
        }

        /// <summary>
        /// Путь попадает в командную строку и .cmd, поэтому недопустимы символы,
        /// ломающие кавычки и подстановку: кавычка, перевод строки, проценты и спецсимволы.
        /// </summary>
        public static bool IsSafePath(string path)
        {
            if (path == null) return true;
            foreach (var symbol in new char[] { '"', '\n', '\r', '%', '!', '^', '&', '|', '<', '>' })
            {
                if (path.IndexOf(symbol) >= 0) return false;
            }
            if (path.EndsWith(" ", StringComparison.Ordinal)) return false;
            return true;
        }

        public static bool IsElevated()        {
            try
            {
                var identity = System.Security.Principal.WindowsIdentity.GetCurrent();
                var principal = new System.Security.Principal.WindowsPrincipal(identity);
                return principal.IsInRole(System.Security.Principal.WindowsBuiltInRole.Administrator);
            }
            catch
            {
                return false;
            }
        }
    }
}
