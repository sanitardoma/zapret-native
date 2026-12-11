using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Threading;

namespace ZapretNative
{
    /// <summary>Точка входа: права администратора, единственный экземпляр и запуск окна.</summary>
    public static class Program
    {
        private static MainWindow _window;
        // Mutex должен жить всё время работы: локальную переменную забирает GC,
        // и тогда второй экземпляр спокойно запускается.
        private static Mutex _singleInstance;

        [STAThread]
        public static void Main(string[] args)
        {
            // Профиль TLS из настроек: по умолчанию 1.2 (как в прежней версии),
            // потому что провайдер режет TLS 1.3 ClientHello для Discord.
            try
            {
                var bootStore = new ConfigStore();
                var bootCfg = bootStore.Load();
                Loc.Set(bootCfg.Lang);
                TlsSetup.Apply(bootCfg.TlsMode);
            }
            catch
            {
                TlsSetup.Apply("12");
            }
            bool noElevate = args != null && args.Any(a => string.Equals(a, "--no-elevate", StringComparison.OrdinalIgnoreCase));
            bool minimized = args != null && args.Any(a => string.Equals(a, "--minimized", StringComparison.OrdinalIgnoreCase));
            bool scanOnStart = args != null && args.Any(a => string.Equals(a, "--scan", StringComparison.OrdinalIgnoreCase));
            bool safeMode = args != null && args.Any(a => string.Equals(a, "--safe", StringComparison.OrdinalIgnoreCase));
            bool ensure = args != null && args.Any(a => string.Equals(a, "--ensure", StringComparison.OrdinalIgnoreCase));
            if (ensure)
            {
                // Запуск из сторожевой задачи: тихо, без UAC и без окна.
                noElevate = true;
                minimized = true;
            }
            string screen = null;
            if (args != null)
            {
                foreach (var arg in args)
                {
                    if (arg.StartsWith("--screen:", StringComparison.OrdinalIgnoreCase)) screen = arg.Substring("--screen:".Length);
                }
            }
            bool elevated = ConfigStore.IsElevated();

            string selfTest = null;
            if (args != null)
            {
                foreach (var arg in args)
                {
                    if (arg.StartsWith("--selftest:", StringComparison.OrdinalIgnoreCase)) selfTest = arg.Substring("--selftest:".Length);
                    // --diagnose как в bypass-tray: отчёт о состоянии без открытия окна.
                    if (string.Equals(arg, "--diagnose", StringComparison.OrdinalIgnoreCase)) selfTest = "report";
                }
            }
            if (!string.IsNullOrEmpty(selfTest))
            {
                RunSelfTest(selfTest);
                return;
            }
            if (!noElevate && !elevated && !safeMode)
            {
                try
                {
                    var info = new ProcessStartInfo
                    {
                        FileName = Process.GetCurrentProcess().MainModule.FileName,
                        UseShellExecute = true,
                        Verb = "runas"
                    };
                    Process.Start(info);
                    return;
                }
                catch
                {
                    // UAC отменён — продолжаем без прав; обход DPI будет недоступен.
                }
            }

            bool created;
            _singleInstance = new Mutex(true, @"Local\ZapretNative.Single", out created);
            if (!created)
            {
                try
                {
                    using (var show = EventWaitHandle.OpenExisting(@"Local\ZapretNative.Show"))
                    {
                        show.Set();
                    }
                }
                catch
                {
                    ShowAlreadyRunning();
                }
                return;
            }

            var showEvent = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\ZapretNative.Show");
            var watcher = new Thread(delegate ()
            {
                while (true)
                {
                    showEvent.WaitOne();
                    var target = _window;
                    if (target != null)
                    {
                        target.Dispatcher.BeginInvoke(new Action(delegate { target.ShowFromTray(); }));
                    }
                }
            });
            watcher.IsBackground = true;
            watcher.Start();

            var app = new System.Windows.Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            var store = new ConfigStore();
            bool isSelfTest = args != null && args.Any(a => a.StartsWith("--selftest", StringComparison.OrdinalIgnoreCase));
            if (!isSelfTest)
            {
                string guardMessage;
                if (UpdateGuard.OnStart(store.DataDir, Process.GetCurrentProcess().MainModule.FileName, out guardMessage))
                {
                    return;
                }
                if (!string.IsNullOrEmpty(guardMessage))
                {
                    try { File.AppendAllText(Path.Combine(store.DataDir, "zapret-native.log"), DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " [warn] " + guardMessage + Environment.NewLine, Encoding.UTF8); } catch { }
                }
            }
            AppDomain.CurrentDomain.UnhandledException += delegate (object sender, UnhandledExceptionEventArgs e)
            {
                LogCrash(e.ExceptionObject as Exception);
            };
            app.DispatcherUnhandledException += delegate (object sender, DispatcherUnhandledExceptionEventArgs e)
            {
                LogCrash(e.Exception);
                e.Handled = true;
            };

            var state = new App(store, elevated, safeMode);
            if (!isSelfTest && ConfigStore.Normalize(state.Cfg))
            {
                state.SaveNow();
                state.Log.Info("Конфиг проверен: значения приведены к допустимым");
            }
            if (!isSelfTest)
            {
                string browserInfo;
                if (BrowserProxy.IsOn(state)) BrowserProxy.Apply(state, out browserInfo);
                else if (!string.IsNullOrEmpty(state.Cfg.BrowserVpnBackup)) BrowserProxy.Restore(state, out browserInfo);
            }
            if (!isSelfTest) KillSwitch.Cleanup();
            Theme.Set(!string.Equals(state.Cfg.Theme, "light", StringComparison.OrdinalIgnoreCase));
            var window = new MainWindow(state);
            _window = window;
            state.Window = window;
            app.MainWindow = window;
            if (!string.IsNullOrEmpty(screen)) window.Navigate(screen);
            if (scanOnStart)
            {
                window.Dispatcher.BeginInvoke(new Action(delegate { window.StartScan(); }));
            }
            if (!minimized && !state.Cfg.StartMinimized)
            {
                window.Show();
            }
            if (!state.Cfg.WizardDone && !minimized && !ensure && !state.Cfg.StartMinimized && string.IsNullOrEmpty(screen))
            {
                window.Dispatcher.BeginInvoke(new Action(delegate { window.ShowWizard(); }));
            }
            app.Run();
            GC.KeepAlive(_singleInstance);
        }

        private static void RunSelfTest(string mode)
        {
            var store = new ConfigStore();
            // самопроверки ничего не меняют в системе: без LAN-прокси, QUIC и проверок версии
            var state = new App(store, ConfigStore.IsElevated(), true);
            try
            {
                if (string.Equals(mode, "speed", StringComparison.OrdinalIgnoreCase))
                {
                    var speed = SpeedEngine.MeasureAsync(SpeedEngine.Urls(state.Cfg.SpeedTestUrl), state.Cfg.SpeedTestBytes, 8000).GetAwaiter().GetResult();
                    state.Log.Info(string.Format("Самопроверка скорости: {0:0.00} Мбит/с ({1})", speed.Mbps, speed.Url));
                }
                else if (string.Equals(mode, "checks", StringComparison.OrdinalIgnoreCase))
                {
                    var targets = CheckEngine.WithEssentials(state.Cfg.Targets);
                    var results = CheckEngine.RunAsync(targets, state.Cfg.CheckTimeoutSeconds).GetAwaiter().GetResult();
                    foreach (var result in results)
                    {
                        state.Log.Info("Проверка " + result.Name + ": " + (result.Ok ? "ок" : (string.IsNullOrEmpty(result.Cause) ? "сеть" : result.Cause)) + " · " + result.Ms + " мс");
                    }
                    state.Log.Info("Самопроверка проверок: " + results.Count(r => r.Ok) + " из " + results.Count);
                }
                else if (string.Equals(mode, "all", StringComparison.OrdinalIgnoreCase))
                {
                    state.Log.Info("Самопроверка: TLS " + TlsSetup.Title(state.Cfg.TlsMode));
                    var targets = CheckEngine.WithEssentials(state.Cfg.Targets);
                    var results = CheckEngine.RunAsync(targets, state.Cfg.CheckTimeoutSeconds).GetAwaiter().GetResult();
                    foreach (var result in results)
                    {
                        state.Log.Info("  " + result.Name + ": " + (result.Ok ? "ок" : (string.IsNullOrEmpty(result.Cause) ? "сеть" : result.Cause)) + " · " + result.Ms + " мс");
                    }
                    state.Log.Info("Самопроверка: целей доступно " + results.Count(r => r.Ok) + " из " + results.Count);
                    var speed = SpeedEngine.MeasureAsync(SpeedEngine.Urls(state.Cfg.SpeedTestUrl), state.Cfg.SpeedTestBytes, 8000).GetAwaiter().GetResult();
                    state.Log.Info(string.Format("Самопроверка: скорость {0:0.0} Мбит/с ({1})", speed.Mbps, speed.Url));
                    var local = ZapretUpdater.LocalVersion(state.Cfg.ZapretDir);
                    var latest = ZapretUpdater.LatestVersionAsync(8).GetAwaiter().GetResult();
                    state.Log.Info("Самопроверка: zapret локально " + local + ", на GitHub " + (string.IsNullOrEmpty(latest) ? "неизвестно" : latest));
                    // имя сети и адаптер определяются в фоне: даём им пару секунд
                    NetworkInfo.Prime();
                    for (int i = 0; i < 15 && NetworkInfo.Name() == "сеть"; i++) System.Threading.Thread.Sleep(200);
                    var adapter = NetworkInfo.AdapterName;
                    string ipv6 = "неизвестно";
                    if (!string.IsNullOrEmpty(adapter)) ipv6 = NetworkInfo.Ipv6Bound(adapter) ? "включён" : "выключен";
                    state.Log.Info("Самопроверка: сеть " + NetworkInfo.Name() + ", адаптер " + (string.IsNullOrEmpty(adapter) ? "?" : adapter) + ", IPv6 " + ipv6 + ", DoH " + NetworkInfo.DohState());
                }
                else if (string.Equals(mode, "exit", StringComparison.OrdinalIgnoreCase))
                {
                    string startError;
                    bool started = state.Zapret.Start(state.Cfg.Preset, out startError);
                    state.Log.Info("Самопроверка выхода: пресет стартовал " + (started ? "да" : "нет (" + startError + ")"));
                    state.Shutdown();
                    System.Threading.Thread.Sleep(1500);
                    int left = 0;
                    foreach (var process in Process.GetProcessesByName("winws2")) { left++; process.Dispose(); }
                    state.Log.Info("Самопроверка выхода: winws2 после остановки " + left);
                }
                else if (string.Equals(mode, "fp", StringComparison.OrdinalIgnoreCase))
                {
                    NetworkInfo.PrimeFingerprint();
                    for (int i = 0; i < 30; i++) { System.Threading.Thread.Sleep(150); if (!string.IsNullOrEmpty(NetworkInfo.FingerprintCached())) break; }
                    var fpBefore = state.Cfg.FingerprintPresets.Count;
                    state.RememberFingerprintPreset("general.bat");
                    System.Threading.Thread.Sleep(1200);
                    var fpValue = NetworkInfo.FingerprintCached();
                    bool stored = !string.IsNullOrEmpty(fpValue) && state.Cfg.FingerprintPresets.ContainsKey(fpValue);
                    state.Log.Info("Самопроверка отпечатка: " + fpValue + ", запись " + stored + ", записей " + state.Cfg.FingerprintPresets.Count + " (было " + fpBefore + ")");
                    if (stored) { state.Cfg.FingerprintPresets.Remove(fpValue); state.Save(); }
                }
                else if (string.Equals(mode, "updateguard", StringComparison.OrdinalIgnoreCase))
                {
                    var folder = Path.Combine(Path.GetTempPath(), "zapret-guard-" + Guid.NewGuid().ToString("N"));
                    Directory.CreateDirectory(folder);
                    var self = Process.GetCurrentProcess().MainModule.FileName;
                    bool armed = UpdateGuard.Arm(folder, self);
                    var afterArm = UpdateGuard.ReadState(folder);
                    string guardMessage;
                    bool rollback1 = UpdateGuard.OnStart(folder, self, out guardMessage);
                    var afterOne = UpdateGuard.ReadState(folder);
                    UpdateGuard.MarkHealthy(folder);
                    bool healthy = !File.Exists(UpdateGuard.StatePath(folder));
                    var previous = File.Exists(UpdateGuard.PreviousExe(folder));
                    state.Log.Info("Самопроверка защиты обновления: сохранение " + armed + ", счётчик " + (afterArm == null ? -1 : afterArm.Crashes) +
                        ", после запуска " + (afterOne == null ? -1 : afterOne.Crashes) + ", откат на первом запуске " + rollback1 +
                        ", предыдущая версия " + previous + ", подтверждение " + healthy);
                    try { Directory.Delete(folder, true); } catch { }
                }
                else if (string.Equals(mode, "history", StringComparison.OrdinalIgnoreCase))
                {
                    try { Directory.Delete(Path.Combine(state.Store.DataDir, "history-test"), true); } catch { }
                    var folder = Path.Combine(state.Store.DataDir, "history-test");
                    Directory.CreateDirectory(folder);
                    var file = Path.Combine(folder, "config-test.json");
                    File.WriteAllText(file, "{ \"Lang\": \"ru\" }", new UTF8Encoding(false));
                    ConfigHistory.ResetThrottle();
                    ConfigHistory.Capture(file, folder);
                    File.WriteAllText(file, "{ \"Lang\": \"en\", \"Theme\": \"light\" }", new UTF8Encoding(false));
                    ConfigHistory.ResetThrottle();
                    ConfigHistory.Capture(file, folder);
                    var snapshots = ConfigHistory.List(folder);
                    var current = File.ReadAllText(file, Encoding.UTF8);
                    ConfigSnapshot older = null;
                    foreach (var snap in snapshots)
                    {
                        if (!string.Equals(File.ReadAllText(snap.Path, Encoding.UTF8), current, StringComparison.Ordinal)) { older = snap; break; }
                    }
                    var diff = older == null ? "нет отличий" : ConfigHistory.Diff(older.Path, file);
                    bool restored = false;
                    string restoreError;
                    if (older != null) restored = ConfigHistory.Restore(older.Path, file, out restoreError);
                    var text = restored ? File.ReadAllText(file, Encoding.UTF8) : "";
                    state.Log.Info("Самопроверка истории: снимков " + snapshots.Count + ", отличия «" + diff + "», откат " + restored + ", содержимое «" + text.Replace(Environment.NewLine, " ") + "»");
                    try { Directory.Delete(folder, true); } catch { }
                }
                else if (string.Equals(mode, "tgwatch", StringComparison.OrdinalIgnoreCase))
                {
                    state.Cfg.TgWatchdog = true;
                    string startError;
                    bool started = state.Tg.Start(out startError);
                    System.Threading.Thread.Sleep(1500);
                    int killed = 0;
                    foreach (var process in Process.GetProcessesByName("TgWsProxy_windows"))
                    {
                        try { process.Kill(); killed++; } catch { }
                        try { process.Dispose(); } catch { }
                    }
                    System.Threading.Thread.Sleep(1200);
                    state.TgWatchdogRun();
                    System.Threading.Thread.Sleep(7000);
                    state.Log.Info("Самопроверка сторожа Telegram: запуск " + started + ", убито " + killed + ", поднялся " + state.Tg.Running);
                    state.Tg.Stop();
                    state.Cfg.TgWatchdog = false;
                }
                else if (string.Equals(mode, "tod", StringComparison.OrdinalIgnoreCase))
                {
                    var hourKey = DateTime.Now.Hour.ToString();
                    state.RememberHourPreset("general.bat");
                    string stored;
                    bool has = state.Cfg.HourPresets.TryGetValue(hourKey, out stored) && stored == "general.bat";
                    state.Log.Info("Самопроверка пресета по часам: " + hourKey + ":00 → " + (has ? stored : "нет") + ", включено " + state.Cfg.TimeOfDayPresets);
                    if (has) { state.Cfg.HourPresets.Remove(hourKey); state.Save(); }
                }
                else if (string.Equals(mode, "report", StringComparison.OrdinalIgnoreCase))
                {
                    var path = state.ExportProblemReport();
                    bool exists = !string.IsNullOrEmpty(path) && File.Exists(path);
                    var text = exists ? File.ReadAllText(path, Encoding.UTF8) : "";
                    bool health = text.IndexOf("Здоровье:", StringComparison.Ordinal) >= 0;
                    bool journal = text.IndexOf("=== журнал", StringComparison.Ordinal) >= 0;
                    bool secrets = text.IndexOf("\"LanProxyPasswordEnc\": \"\"", StringComparison.Ordinal) >= 0 || text.IndexOf("LanProxyPasswordEnc", StringComparison.Ordinal) < 0;
                    state.Log.Info("Самопроверка отчёта: файл " + exists + ", здоровье " + health + ", журнал " + journal + ", секреты " + secrets);
                    if (exists) File.Delete(path);
                }
                else if (string.Equals(mode, "diag", StringComparison.OrdinalIgnoreCase))
                {
                    state.Diagnose();
                    for (int i = 0; i < 120; i++)
                    {
                        System.Threading.Thread.Sleep(500);
                        if (state.LastDiagnosis != null) break;
                    }
                    state.Log.Info("Самопроверка диагноза: " + (state.LastDiagnosis == null ? "нет результата" : state.LastDiagnosis.Summary));
                    if (state.LastDiagnosis != null) state.Log.Info("  " + state.LastDiagnosis.Recommendation);
                }
                else if (string.Equals(mode, "blackbox", StringComparison.OrdinalIgnoreCase))
                {
                    state.Log.Info("Самопроверка чёрного ящика: пишу тестовые записи");
                    for (int i = 0; i < 5; i++) state.Log.Info("blackbox test line " + i);
                    var dump = state.DumpBlackBox();
                    bool exists = !string.IsNullOrEmpty(dump) && File.Exists(dump);
                    var content = exists ? File.ReadAllText(dump, Encoding.UTF8) : "";
                    state.Log.Info("Самопроверка чёрного ящика: файл " + exists + ", состояние " + (content.IndexOf("Обход:", StringComparison.Ordinal) >= 0) + ", записи " + (content.IndexOf("blackbox test line 4", StringComparison.Ordinal) >= 0));
                    if (exists) File.Delete(dump);
                }
                else if (string.Equals(mode, "net", StringComparison.OrdinalIgnoreCase))
                {
                    NetworkInfo.PrimeFingerprint();
                    for (int i = 0; i < 30; i++) { System.Threading.Thread.Sleep(150); if (!string.IsNullOrEmpty(NetworkInfo.FingerprintCached())) break; }
                    state.Log.Info("Самопроверка сети: имя " + NetworkInfo.Name() + ", отпечаток " + NetworkInfo.FingerprintCached() + ", DoH " + NetworkInfo.DohState());
                }
                else if (string.Equals(mode, "config", StringComparison.OrdinalIgnoreCase))
                {
                    var original = File.ReadAllText(state.Store.ConfigPath, Encoding.UTF8);
                    var temp = Path.Combine(state.Store.DataDir, "config-import-test.json");
                    string error;
                    bool exported = state.ExportConfig(temp, out error);
                    var content = File.ReadAllText(temp, Encoding.UTF8).Replace("\"Lang\": \"ru\"", "\"Lang\": \"en\"");
                    File.WriteAllText(temp, content, new UTF8Encoding(false));
                    bool imported = state.ImportConfig(temp, out error);
                    bool locked = state.ConfigLocked;
                    state.Save();
                    var after = File.ReadAllText(state.Store.ConfigPath, Encoding.UTF8);
                    bool kept = after.IndexOf("\"Lang\": \"en\"", StringComparison.Ordinal) >= 0;
                    bool restored = false;
                    try { File.WriteAllText(state.Store.ConfigPath, original, new UTF8Encoding(false)); restored = true; } catch { }
                    try { File.Delete(temp); } catch { }
                    state.UnlockConfig();
                    state.Log.Info("Самопроверка импорта: экспорт " + exported + ", импорт " + imported +
                        ", блокировка сохранения " + locked + ", импорт не перезаписан " + kept + ", конфиг восстановлен " + restored);
                }
                else if (string.Equals(mode, "tgd", StringComparison.OrdinalIgnoreCase))
                {
                    state.Log.Info("Самопроверка Telegram: скачиваю tg-ws-proxy…");
                    string dlError;
                    bool ok = state.Tg.Download(out dlError);
                    state.Log.Info("Самопроверка Telegram: скачивание " + (ok ? "успешно (" + state.Cfg.TgExe + ")" : "не удалось (" + dlError + ")"));
                    if (ok) state.Save();
                }
                else if (string.Equals(mode, "tg", StringComparison.OrdinalIgnoreCase))
                {
                    if (!state.Tg.Configured)
                    {
                        state.Log.Warn("Самопроверка Telegram: мост не настроен");
                    }
                    else
                    {
                        string tgError;
                        bool started = state.Tg.Start(out tgError);
                        System.Threading.Thread.Sleep(4000);
                        state.Log.Info("Самопроверка Telegram: запуск " + (started ? "да" : "нет (" + tgError + ")") + ", работает " + state.Tg.Running + ", ссылка " + (string.IsNullOrEmpty(state.Tg.Link) ? "не получена" : state.Tg.Link));
                        state.Tg.Stop();
                        System.Threading.Thread.Sleep(500);
                        state.Log.Info("Самопроверка Telegram: после остановки работает " + state.Tg.Running);
                    }
                }
                else if (string.Equals(mode, "unit", StringComparison.OrdinalIgnoreCase))
                {
                    RunUnitTests(state);
                }
                else if (string.Equals(mode, "stress", StringComparison.OrdinalIgnoreCase))
                {
                    RunStressTest(state);
                }
                else if (string.Equals(mode, "cmd", StringComparison.OrdinalIgnoreCase))
                {
                    var parsed = PresetParser.Parse(state.Cfg.ZapretDir, state.Cfg.Preset);
                    state.Log.Info(parsed.Ok ? "Разбор пресета: " + parsed.Args : "Разбор пресета не удался: " + parsed.Error);
                    int okCount = 0;
                    var failed = new System.Collections.Generic.List<string>();
                    foreach (var preset in state.Cfg.Presets)
                    {
                        var item = PresetParser.Parse(state.Cfg.ZapretDir, preset);
                        if (item.Ok) okCount++;
                        else failed.Add(preset + " (" + item.Error + ")");
                    }
                    state.Log.Info("Разбор всех пресетов: ок " + okCount + " из " + state.Cfg.Presets.Count);
                    foreach (var item in failed) state.Log.Warn("  не разобрать: " + item);
                }
                else if (string.Equals(mode, "lan", StringComparison.OrdinalIgnoreCase))
                {
                    RunLanSelfTest(state);
                }
                else if (string.Equals(mode, "quic", StringComparison.OrdinalIgnoreCase))
                {
                    int rules = QuicBlock.Apply(true, state.Cfg.QuicDiscord, state.Log);
                    state.Log.Info("Самопроверка QUIC: правил создано " + rules);
                    QuicBlock.Remove(state.Log);
                    state.Log.Info("Самопроверка QUIC: правила удалены");
                }
                else if (string.Equals(mode, "scan", StringComparison.OrdinalIgnoreCase))
                {
                    state.Scanner.RunAsync().GetAwaiter().GetResult();
                    state.Log.Info("Самопроверка подбора: " + (string.IsNullOrEmpty(state.Scanner.Best) ? "лучший не найден (" + state.Scanner.Error + ")" : "лучший " + state.Scanner.Best));
                    state.Log.Info("Пресет после подбора: '" + state.Cfg.Preset + "'");
                    state.Save();
                }
                else
                {
                    state.Log.Warn("Неизвестная самопроверка: " + mode);
                }
            }
            catch (Exception ex)
            {
                state.Log.Error("Самопроверка " + mode + " упала: " + ex.Message);
            }
        }

        [System.Runtime.InteropServices.DllImport("user32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
        private static extern int MessageBoxW(IntPtr owner, string text, string caption, uint type);

        /// <summary>Второй экземпляр: если окно первого недоступно (разные права), говорим об этом.</summary>
        private static void ShowAlreadyRunning()
        {
            try { MessageBoxW(IntPtr.Zero, "Запрет уже запущен. Откройте его значок в трее.", "Запрет", 0x40); }
            catch { }
        }

        /// <summary>Самопроверка LAN-прокси: локальный слушатель и запрос через прокси.</summary>
        private static void RunLanSelfTest(App state)
        {
            var listener = new System.Net.HttpListener();
            int targetPort = 18081;
            var proxy = new LanProxy(state.Cfg, state.Log);
            string savedUser = state.Cfg.LanProxyUser;
            string savedEnc = state.Cfg.LanProxyPasswordEnc;
            string savedPlain = state.Cfg.LanProxyPassword;
            try
            {
                // Проверяем и защищённый режим: логин обязателен, без него 407.
                state.Cfg.LanProxyUser = "test";
                state.Cfg.LanProxyPassword = "";
                state.Cfg.LanProxyPasswordEnc = Secrets.Protect("testpass");
                listener.Prefixes.Add("http://127.0.0.1:" + targetPort + "/");
                listener.Start();
                var serve = System.Threading.Tasks.Task.Run(delegate
                {
                    try
                    {
                        var context = listener.GetContext();
                        var body = System.Text.Encoding.UTF8.GetBytes("ok-lan-proxy");
                        context.Response.ContentLength64 = body.Length;
                        context.Response.OutputStream.Write(body, 0, body.Length);
                        context.Response.Close();
                    }
                    catch
                    {
                    }
                });
                string error;
                if (!proxy.Start(out error))
                {
                    state.Log.Error("Самопроверка LAN-прокси: " + error);
                    return;
                }
                System.Threading.Thread.Sleep(400);
                string auth = Convert.ToBase64String(System.Text.Encoding.UTF8.GetBytes("test:testpass"));
                using (var client = new System.Net.Sockets.TcpClient())
                {
                    client.Connect("127.0.0.1", proxy.Port);
                    client.ReceiveTimeout = 8000;
                    var stream = client.GetStream();
                    var request = "GET http://127.0.0.1:" + targetPort + "/ HTTP/1.1\r\nHost: 127.0.0.1:" + targetPort +
                        "\r\nProxy-Authorization: Basic " + auth + "\r\nConnection: close\r\n\r\n";
                    var bytes = System.Text.Encoding.ASCII.GetBytes(request);
                    stream.Write(bytes, 0, bytes.Length);
                    var reader = new StreamReader(stream, System.Text.Encoding.ASCII);
                    var response = reader.ReadToEnd();
                    state.Log.Info("Самопроверка LAN-прокси: " + (response.IndexOf("ok-lan-proxy") >= 0 ? "работает" : "ответ не получен"));
                }
                // Отдельно: без авторизации должно быть 407.
                using (var client = new System.Net.Sockets.TcpClient())
                {
                    client.Connect("127.0.0.1", proxy.Port);
                    client.ReceiveTimeout = 5000;
                    var stream = client.GetStream();
                    var request = "GET http://127.0.0.1:" + targetPort + "/ HTTP/1.1\r\nHost: 127.0.0.1:" + targetPort + "\r\nConnection: close\r\n\r\n";
                    var bytes = System.Text.Encoding.ASCII.GetBytes(request);
                    stream.Write(bytes, 0, bytes.Length);
                    var reader = new StreamReader(stream, System.Text.Encoding.ASCII);
                    var response = reader.ReadToEnd();
                    state.Log.Info("Самопроверка LAN-прокси: без пароля " + (response.IndexOf("407") >= 0 ? "закрыт (верно)" : "ОТКРЫТ (ошибка)"));
                }
                serve.Wait(3000);
            }
            catch (Exception ex)
            {
                state.Log.Error("Самопроверка LAN-прокси: " + ex.Message);
            }
            finally
            {
                proxy.Stop();
                state.Cfg.LanProxyUser = savedUser;
                state.Cfg.LanProxyPasswordEnc = savedEnc;
                state.Cfg.LanProxyPassword = savedPlain;
                try { listener.Stop(); } catch { }
            }
        }


        /// <summary>
        /// Стресс-тест: параллельные сохранения конфига и записи журнала из многих
        /// потоков. Проверяет, что файлы остаются целыми (замки работают).
        /// </summary>
        private static void RunStressTest(App state)
        {
            int startLines = 0;
            try { startLines = File.ReadAllLines(state.Log.FilePath, Encoding.UTF8).Length; }
            catch { }
            var tasks = new System.Collections.Generic.List<System.Threading.Tasks.Task>();
            for (int i = 0; i < 120; i++)
            {
                int copy = i;
                tasks.Add(System.Threading.Tasks.Task.Run(delegate
                {
                    state.Cfg.LastSpeedMbps = copy;
                    state.Save();
                    state.Log.Info("stress " + copy);
                    state.Log.Warn("stress warn " + copy);
                }));
            }
            try
            {
                System.Threading.Tasks.Task.WaitAll(tasks.ToArray(), 60000);
            }
            catch (Exception ex)
            {
                state.Log.Error("Стресс-тест: " + ex.Message);
            }
            int configErrors = 0;
            try
            {
                var text = File.ReadAllText(state.Store.ConfigPath, Encoding.UTF8);
                var parsed = new System.Web.Script.Serialization.JavaScriptSerializer().Deserialize<AppConfig>(text);
                if (parsed == null || string.IsNullOrEmpty(parsed.ZapretDir)) configErrors++;
            }
            catch
            {
                configErrors++;
            }
            int badLines = 0;
            try
            {
                var all = File.ReadAllLines(state.Log.FilePath, Encoding.UTF8);
                for (int i = startLines; i < all.Length; i++)
                {
                    var line = all[i];
                    if (line.Length == 0) continue;
                    if (!System.Text.RegularExpressions.Regex.IsMatch(line, "^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} \\[")) badLines++;
                }
            }
            catch
            {
                badLines = -1;
            }
            state.Log.Info("Стресс-тест: потоков 120, битых строк журнала " + badLines + ", ошибок конфига " + configErrors);
        }

        /// <summary>Юнит-проверки чистых функций: TLS, пути, секреты, домены, разбор пресета.</summary>
        private static void RunUnitTests(App state)
        {
            int total = 0;
            var failures = new System.Collections.Generic.List<string>();
            Action<string, bool> check = delegate (string name, bool ok)
            {
                total++;
                if (!ok) failures.Add(name);
            };
            check("TlsSetup.Normalize 13", TlsSetup.Normalize("13") == "13");
            check("TlsSetup.Normalize auto", TlsSetup.Normalize("auto") == "auto");
            check("TlsSetup.Normalize fallback", TlsSetup.Normalize("что-то") == "12");
            check("TlsSetup.Title авто", TlsSetup.Title("auto").IndexOf("авто", StringComparison.OrdinalIgnoreCase) >= 0);
            check("IsSafePath обычный", ConfigStore.IsSafePath(@"C:\zapret"));
            check("IsSafePath кавычка", !ConfigStore.IsSafePath("C:\\a\"b"));
            check("IsSafePath процент", !ConfigStore.IsSafePath("C:\\a%b"));
            check("IsSafePath амперсанд", !ConfigStore.IsSafePath("C:\\a&b"));
            var secret = Secrets.Protect("пароль-123");
            check("DPAPI шифрует", secret.Length > 0 && secret.IndexOf("пароль", StringComparison.Ordinal) < 0);
            check("DPAPI расшифровывает", Secrets.Unprotect(secret) == "пароль-123");
            check("FixedTimeEquals равно", Secrets.FixedTimeEquals("abc", "abc"));
            check("FixedTimeEquals разное", !Secrets.FixedTimeEquals("abc", "abd"));
            check("Домен нормализуется", ZapretLists.NormalizeDomain("Example.COM") == "example.com");
            check("Домен с пробелом отклонён", ZapretLists.NormalizeDomain("bad domain") == null);
            check("Домен без точки отклонён", ZapretLists.NormalizeDomain("nodot") == null);
            check("Домен с дефисом в начале отклонён", ZapretLists.NormalizeDomain("-x.com") == null);
            check("Клавиша Z", Hotkeys.KeyFromLetter("z", 0) == 0x5A);
            check("Клавиша по умолчанию", Hotkeys.KeyFromLetter("1", 7) == 7);
            if (state.Zapret.Installed)
            {
                var preset = PresetParser.Parse(state.Cfg.ZapretDir, state.Cfg.Preset);
                check("Разбор текущего пресета", preset.Ok);
            }
            else
            {
                // На чистой машине и в CI zapret может быть не установлен:
                // проверка разбора не должна ронять набор.
                state.Log.Info("Самопроверка unit: разбор пресета пропущен (zapret не установлен)");
            }
            check("Драйвер отвечает", !string.IsNullOrEmpty(state.Zapret.DriverState()));
            Loc.Set("en");
            check("DoH состояние читается", NetworkInfo.DohStateFresh() == "включён" || NetworkInfo.DohStateFresh() == "выключен" || NetworkInfo.DohStateFresh() == "не поддерживается системой");
            check("Здоровье: хорошая сеть", HealthScore.Compute(12, 12, 100, 300, 0.96) >= 80);
            check("Здоровье: без данных", HealthScore.Compute(0, 0, 0, 0, 0) == 0);
            check("Здоровье: плохая сеть", HealthScore.Compute(3, 12, 10, 900, 0.4) < 40);
            check("Откат: 2 падения мало", !UpdateGuard.ShouldRollback(2, true));
            check("Откат: 3 падения", UpdateGuard.ShouldRollback(3, true));
            check("Откат: нет предыдущей версии", !UpdateGuard.ShouldRollback(3, false));
            check("Локализация: Главная → Home", Loc.T("Главная") == "Home");
            var hashFile = Path.Combine(Path.GetTempPath(), "zapret-hash-test.bin");
            File.WriteAllText(hashFile, "abc");
            check("SHA-256 файла", HashUtil.Sha256File(hashFile).StartsWith("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", StringComparison.OrdinalIgnoreCase));
            check("SHA-256 несовпадение", !HashUtil.Matches(hashFile, "deadbeef"));
            check("Обновление: новая версия", AppUpdater.IsNewer(new UpdateManifest { Version = "99.0.0", Url = "x" }));
            check("Обновление: та же версия", !AppUpdater.IsNewer(new UpdateManifest { Version = App.Version, Url = "x" }));
            try { File.Delete(hashFile); } catch { }
            check("Тег релиза: v1.12.0", ZapretUpdater.SafeTag("v1.12.0") == "1.12.0");
            var browserDir = Path.Combine(Path.GetTempPath(), "zapret-browser-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(browserDir);
            File.WriteAllText(Path.Combine(browserDir, "base.bat"),
                "start \"zapret\" /min \"%BIN%winws2.exe\" --wf-tcp-out=1,2 --wf-udp-out=3 ^\r\n--lua-init=@\"x\"\r\n");
            string browserError;
            bool browserBuilt = BrowserPreset.Build(browserDir, "base.bat", false, out browserError);
            check("Браузерный пресет создаётся", browserBuilt);
            var browserText = browserBuilt ? File.ReadAllText(Path.Combine(browserDir, BrowserPreset.Name)) : "";
            check("Браузерный пресет: TCP 80,443", browserText.IndexOf("--wf-tcp-out=80,443", StringComparison.Ordinal) >= 0);
            check("Браузерный пресет: UDP 443", browserText.IndexOf("--wf-udp-out=443", StringComparison.Ordinal) >= 0);
            check("Браузерный пресет: старые фильтры убраны", browserText.IndexOf("=1,2", StringComparison.Ordinal) < 0);
            try { Directory.Delete(browserDir, true); } catch { }
            var badCfg = new AppConfig();
            badCfg.CheckTimeoutSeconds = -5;
            badCfg.IncyPort = 70000;
            badCfg.Theme = "neon";
            badCfg.Scenario = "hack";
            badCfg.Preset = "../evil.bat";
            badCfg.WindowWidth = 10;
            check("Конфиг нормализуется", ConfigStore.Normalize(badCfg));
            check("Таймаут в диапазоне", badCfg.CheckTimeoutSeconds == 1);
            check("Порт в диапазоне", badCfg.IncyPort == 10808 || badCfg.IncyPort == 65535);
            check("Тема по умолчанию", badCfg.Theme == "dark");
            check("Сценарий по умолчанию", badCfg.Scenario == "auto");
            check("Пресет без пути", badCfg.Preset == "");
            check("Ширина окна в диапазоне", badCfg.WindowWidth >= 1000);
            check("PAC: домены", BrowserProxy.BuildPac(new string[] { "youtube.com" }, false, 10808)
                .IndexOf("dnsDomainIs(host, \".\" + list[i])", StringComparison.Ordinal) >= 0);
            check("Отчёт: секреты скрыты", SupportBundle.RedactConfig(
                "{\"TgPassword\":\"p\",\"ProxyBackup\":\"b\",\"Preset\":\"general.bat\"}").IndexOf("***", StringComparison.Ordinal) >= 0);
            check("PAC: режим всего браузера", BrowserProxy.BuildPac(new string[0], true, 10808)
                .IndexOf("return proxy;", StringComparison.Ordinal) >= 0);
            var failedChecks = new System.Collections.Generic.List<CheckResult>();
            failedChecks.Add(new CheckResult { Name = "YouTube", Ok = false, Cause = "RST", Ms = 0 });
            failedChecks.Add(new CheckResult { Name = "Discord", Ok = false, Cause = "UDP", Ms = 0 });
            var diagnosis = DpiDiagnosis.Build(failedChecks, new System.Collections.Generic.List<string> { "general.bat", "fake-split.bat", "discord-udp.bat" });
            check("Диагноз: RST распознан", diagnosis.Summary.IndexOf("RST: 1", StringComparison.Ordinal) >= 0);
            check("Диагноз: UDP распознан", diagnosis.Summary.IndexOf("UDP: 1", StringComparison.Ordinal) >= 0);
            check("Диагноз: совет по split/fake", diagnosis.Recommendation.IndexOf("split/fake", StringComparison.Ordinal) >= 0);
            check("Стабильность: одинаковые прогоны", Math.Abs(PresetScanner.StabilityOf(new System.Collections.Generic.List<double> { 10, 10, 10 }) - 1) < 0.001);
            check("Стабильность: разброс ниже 1", PresetScanner.StabilityOf(new System.Collections.Generic.List<double> { 10, 2 }) < 0.9);
            check("Медиана прогонов", Math.Abs(PresetScanner.MedianScore(new System.Collections.Generic.List<double> { 3, 9, 5 }) - 5) < 0.001);
            check("Тег релиза: пустой", ZapretUpdater.SafeTag("") == "new");
            check("Тег релиза: обход пути", ZapretUpdater.SafeTag("../../evil").IndexOf("..") < 0 && ZapretUpdater.SafeTag("../../evil").IndexOf("/") < 0);
            check("Локализация: неизвестная строка без перевода", Loc.T("нет такого ключа") == "нет такого ключа");
            Loc.Set("ru");
            check("Локализация: русский возвращает исходное", Loc.T("Главная") == "Главная");
            check("Мастер: флаг есть", state.Cfg != null);
            check("ipset состояние", !string.IsNullOrEmpty(ZapretLists.IpsetState(state.Cfg.ZapretDir)));
            var proxy = new LanProxy(state.Cfg, state.Log);
            var password = proxy.EnsurePassword();
            check("Пароль LAN-прокси создан", password.Length >= 8);
            check("Пароль LAN-прокси хранится зашифрованным", !string.IsNullOrEmpty(state.Cfg.LanProxyPasswordEnc) && string.IsNullOrEmpty(state.Cfg.LanProxyPassword));
            state.Save();
            state.Log.Info("Самопроверка unit: " + (total - failures.Count) + " из " + total);
            foreach (var failure in failures) state.Log.Error("  не прошло: " + failure);
        }

        private static void LogCrash(Exception error)
        {
            if (error == null) return;
            try
            {
                var path = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "native-error.txt");
                var text = new StringBuilder();
                text.AppendLine(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
                text.AppendLine(error.ToString());
                File.AppendAllText(path, text.ToString(), Encoding.UTF8);
                var dump = BlackBox.Dump("необработанная ошибка", error);
                if (!string.IsNullOrEmpty(dump)) File.AppendAllText(path, "чёрный ящик: " + dump + "\r\n", Encoding.UTF8);
            }
            catch
            {
            }
        }
    }
}
