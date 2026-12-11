using System;
using System.Collections.Generic;

namespace ZapretNative
{
    /// <summary>Одна проверяемая цель.</summary>
    public sealed class TargetDef
    {
        public string Name { get; set; }
        public string Url { get; set; }
        public string Kind { get; set; }
    }

    /// <summary>Сервер VPN, разобранный из ссылки или добавленный вручную.</summary>
    public sealed class ServerDef
    {
        public string Name { get; set; }
        public string Host { get; set; }
        public string Proto { get; set; }
        public string Raw { get; set; }
    }

    /// <summary>Строка журнала.</summary>
    public sealed class LogLine
    {
        public DateTime At { get; set; }
        public string Level { get; set; }
        public string Text { get; set; }

        public string TimeText
        {
            get { return At.ToString("HH:mm:ss"); }
        }
    }

    /// <summary>Результат проверки одной цели.</summary>
    public sealed class CheckResult
    {
        public string Name { get; set; }
        public string Url { get; set; }
        public bool Ok { get; set; }
        public int Ms { get; set; }
        public string Error { get; set; }
        public string Cause { get; set; }
    }

    /// <summary>Замер скорости для графика на Главной.</summary>
    public sealed class SpeedSample
    {
        public DateTime At { get; set; }
        public int Mbps { get; set; }
        public int Ping { get; set; }
    }

    /// <summary>Одна запись истории подборов: какой пресет выиграл и с каким результатом.</summary>
    public sealed class ScanHistoryEntry
    {
        public DateTime At { get; set; }
        public string Preset { get; set; }
        public int Ok { get; set; }
        public int Total { get; set; }
        public int Ping { get; set; }
        public double Mbps { get; set; }
        public double Stability { get; set; }

        public string Text
        {
            get
            {
                return At.ToString("dd.MM HH:mm") + " · " + (string.IsNullOrEmpty(Preset) ? "—" : Preset) +
                    " · " + Ok + "/" + Total + " · " + Ping + " мс" + (Mbps > 0 ? " · " + Mbps.ToString("0.0") + " Мбит/с" : "");
            }
        }
    }

    /// <summary>Профиль сервиса или игры: что включает и какой бейдж показывает.</summary>
    public sealed class ProfileDef
    {
        public string Id;
        public string Title;
        public string Text;
        public string Badge;
        public bool NeedsVpn;
        public bool EnabledByDefault;
    }

    /// <summary>Настройки приложения; сохраняются в config.json рядом с exe.</summary>
    public sealed class AppConfig
    {
        public string ZapretDir { get; set; }
        public string Preset { get; set; }
        public List<string> Presets { get; set; }
        public List<TargetDef> Targets { get; set; }
        public string Mode { get; set; }
        public bool Quic { get; set; }
        public bool DiscordUdp { get; set; }
        public bool RuDirect { get; set; }
        public bool Autostart { get; set; }
        public bool StartMinimized { get; set; }
        public bool StartBypass { get; set; }
        public bool AutoScan { get; set; }
        public int ScanCandidates { get; set; }
        public int ScanBudgetSeconds { get; set; }
        public string SpeedTestUrl { get; set; }
        public int SpeedTestBytes { get; set; }
        public DateTime LastScanAt { get; set; }
        public bool StopOnExit { get; set; }
        public bool KillSwitch { get; set; }
        public string BrowserVpnMode { get; set; }
        public string BrowserVpnBackup { get; set; }
        public bool BrowserVoice { get; set; }
        public System.Collections.Generic.List<HealthDay> HealthDays { get; set; }
        public System.Collections.Generic.Dictionary<string, string> BestPresets { get; set; }
        public bool Watchdog { get; set; }
        public int WatchdogRestarts { get; set; }
        public int CheckTimeoutSeconds { get; set; }
        public int CheckAttempts { get; set; }
        public bool SystemProxy { get; set; }
        public string ProxyBackup { get; set; }
        public List<ScanHistoryEntry> ScanHistory { get; set; }
        public int ConfigVersion { get; set; }
        public string TlsMode { get; set; }
        public bool QuicDiscord { get; set; }
        public bool RestartDiscordOnSwitch { get; set; }
        public bool SpeedWatch { get; set; }
        public int SpeedWatchMinutes { get; set; }
        public int SpeedWatchMinMbps { get; set; }
        public int LastSpeedMbps { get; set; }
        public DateTime LastSpeedAt { get; set; }
        public bool CheckZapretUpdates { get; set; }
        public string ZapretLatestVersion { get; set; }
        public DateTime ZapretVersionCheckedAt { get; set; }
        public bool DirectWinws { get; set; }
        public string ExtraArgs { get; set; }
        public bool NetProfilesEnabled { get; set; }
        public Dictionary<string, string> NetworkPresets { get; set; }
        public Dictionary<string, string> FingerprintPresets { get; set; }
        public Dictionary<string, string> HourPresets { get; set; }
        public bool TimeOfDayPresets { get; set; }
        public string UpdateManifestUrl { get; set; }
        public int ScanRuns { get; set; }
        public bool ScheduleEnabled { get; set; }
        public string ScheduleOn { get; set; }
        public string ScheduleOff { get; set; }
        public bool Hotkeys { get; set; }
        public string Ipv6DisabledAdapter { get; set; }
        public bool LanProxyEnabled { get; set; }
        public int LanProxyPort { get; set; }
        public string LanProxyUser { get; set; }
        public string LanProxyPassword { get; set; }
        public string LanProxyPasswordEnc { get; set; }
        public bool LanProxyAllowLan { get; set; }
        public bool AutostartBoot { get; set; }
        public bool AutoRestart { get; set; }
        public string PreviousPreset { get; set; }
        public bool RollbackOnWorse { get; set; }
        public bool AntiCheatPause { get; set; }
        public string AntiCheatList { get; set; }
        public string HotkeyBypass { get; set; }
        public string HotkeyVpn { get; set; }
        public string HotkeyDiscord { get; set; }
        public string ScheduleOn2 { get; set; }
        public string ScheduleOff2 { get; set; }
        public List<SpeedSample> SpeedHistory { get; set; }
        public int LastOkCount { get; set; }
        public double LastStability { get; set; }
        public int Mtu { get; set; }
        public string Lang { get; set; }
        public bool WizardDone { get; set; }
        public string Theme { get; set; }
        public string IncyExe { get; set; }
        public int IncyPort { get; set; }
        public string TgExe { get; set; }
        public int TgPort { get; set; }
        public bool TgEnabled { get; set; }
        public string TgArgs { get; set; }
        public bool TgAutoStart { get; set; }
        public bool TgWatchdog { get; set; }
        public string TgLink { get; set; }
        public Dictionary<string, bool> Profiles { get; set; }
        public List<ServerDef> Servers { get; set; }
        public string Scenario { get; set; }
        public int WindowWidth { get; set; }
        public int WindowHeight { get; set; }

        public AppConfig()
        {
            ZapretDir = "";
            Preset = "";
            Presets = new List<string>();
            Targets = new List<TargetDef>();
            Mode = "dpi";
            RuDirect = true;
            DiscordUdp = true;
            AutoScan = true;
            // 0 = проверять все пресеты папки zapret
            ScanCandidates = 0;
            ScanBudgetSeconds = 600;
            StopOnExit = true;
            Watchdog = true;
            WatchdogRestarts = 3;
            CheckTimeoutSeconds = 6;
            CheckAttempts = 2;
            ScanHistory = new List<ScanHistoryEntry>();
            ConfigVersion = 3;
            TlsMode = "12";
            QuicDiscord = true;
            SpeedWatch = true;
            SpeedWatchMinutes = 10;
            SpeedWatchMinMbps = 5;
            CheckZapretUpdates = true;
            NetProfilesEnabled = true;
            NetworkPresets = new Dictionary<string, string>();
            FingerprintPresets = new Dictionary<string, string>();
            HourPresets = new Dictionary<string, string>();
            ScanRuns = 2;
            ScheduleOn = "08:00";
            ScheduleOff = "23:30";
            Hotkeys = true;
            LanProxyPort = 10809;
            LanProxyUser = "zapret";
            LanProxyPassword = "";
            LanProxyPasswordEnc = "";
            PreviousPreset = "";
            RollbackOnWorse = true;
            AntiCheatList = "FACEITClient,faceitservice,vgtray,vgc,EasyAntiCheat,BEService,vanguard";
            HotkeyBypass = "Z";
            HotkeyVpn = "V";
            HotkeyDiscord = "D";
            ScheduleOn2 = "";
            ScheduleOff2 = "";
            SpeedHistory = new List<SpeedSample>();
            ExtraArgs = "";
            TgArgs = "";
            TgLink = "";
            Lang = "ru";
            WizardDone = false;
            SpeedTestUrl = "https://speed.cloudflare.com/__down?bytes=8000000";
            SpeedTestBytes = 8000000;
            Theme = "dark";
            IncyExe = "";
            IncyPort = 10808;
            TgExe = "";
            Profiles = new Dictionary<string, bool>();
            Servers = new List<ServerDef>();
            Scenario = "auto";
            BrowserVpnMode = BrowserProxy.ModeOff;
            BrowserVpnBackup = "";
            BrowserVoice = false;
            HealthDays = new System.Collections.Generic.List<HealthDay>();
            BestPresets = new System.Collections.Generic.Dictionary<string, string>();
            WindowWidth = 1180;
            WindowHeight = 780;
        }

        public static AppConfig Defaults()
        {
            var cfg = new AppConfig();
            cfg.ZapretDir = @"C:\zapret-discord-youtube-2.0.0";
            cfg.IncyExe = @"C:\Program Files\INCY\incy.exe";
            cfg.IncyPort = 10808;
            cfg.Targets.Add(new TargetDef { Name = "YouTube", Url = "https://www.youtube.com", Kind = "http" });
            cfg.Targets.Add(new TargetDef { Name = "YouTube Live", Url = "https://www.youtube.com/live", Kind = "http" });
            cfg.Targets.Add(new TargetDef { Name = "YouTube CDN", Url = "https://manifest.googlevideo.com", Kind = "http" });
            cfg.Targets.Add(new TargetDef { Name = "Discord", Url = "https://discord.com", Kind = "http" });
            cfg.Targets.Add(new TargetDef { Name = "Discord Gateway", Url = "https://gateway.discord.gg", Kind = "http" });
            cfg.Targets.Add(new TargetDef { Name = "Google", Url = "https://www.google.com", Kind = "http" });
            return cfg;
        }

        public bool ProfileOn(string id)
        {
            bool value;
            if (Profiles != null && Profiles.TryGetValue(id, out value)) return value;
            var profile = Profiles_Static(id);
            return profile != null && profile.EnabledByDefault;
        }

        private static ProfileDef Profiles_Static(string id)
        {
            return ZapretNative.Profiles.Find(id);
        }
    }

    /// <summary>Каталог профилей: сервисы, игры и стримы.</summary>
    public static class Profiles
    {
        public static readonly ProfileDef[] All = new ProfileDef[]
        {
            new ProfileDef { Id = "youtube", Title = "YouTube", Text = "Основной видео-сервис: обход DPI без VPN.", Badge = "обход DPI", EnabledByDefault = true },
            new ProfileDef { Id = "youtube-live", Title = "YouTube Live", Text = "Прямые трансляции и чат.", Badge = "обход DPI", EnabledByDefault = true },
            new ProfileDef { Id = "discord", Title = "Discord", Text = "Клиент, голос и вложения.", Badge = "UDP", EnabledByDefault = true },
            new ProfileDef { Id = "discord-voice", Title = "Голос Discord", Text = "Голосовой канал через обход UDP.", Badge = "UDP", EnabledByDefault = true },
            new ProfileDef { Id = "google", Title = "Google", Text = "Поиск и сервисы Google.", Badge = "обход DPI", EnabledByDefault = true },
            new ProfileDef { Id = "telegram", Title = "Telegram", Text = "Через локальный прокси или мост tg-ws-proxy.", Badge = "прокси" },
            new ProfileDef { Id = "twitch", Title = "Twitch", Text = "Стримы и чат без буферизации.", Badge = "обход DPI" },
            new ProfileDef { Id = "steam", Title = "Steam", Text = "Магазин и загрузки; часть CDN требует VPN.", Badge = "нужен VPN" },
            new ProfileDef { Id = "steam-download", Title = "Steam-загрузки", Text = "Загрузки через VPN-профиль.", Badge = "нужен VPN", NeedsVpn = true },
            new ProfileDef { Id = "epic", Title = "Epic Games", Text = "Магазин и лаунчер.", Badge = "обход DPI" },
            new ProfileDef { Id = "battlenet", Title = "Battle.net", Text = "Blizzard-лаунчер и игры.", Badge = "обход DPI" },
            new ProfileDef { Id = "cs2", Title = "CS2", Text = "Игра с античитом: нужен TUN-режим.", Badge = "нужен TUN", NeedsVpn = true },
            new ProfileDef { Id = "dota2", Title = "Dota 2", Text = "Матчи и голос.", Badge = "обход DPI" },
            new ProfileDef { Id = "valorant", Title = "Valorant", Text = "Vanguard конфликтует с обходом — только TUN.", Badge = "нужен TUN", NeedsVpn = true },
            new ProfileDef { Id = "apex", Title = "Apex Legends", Text = "Серверы EA и голос.", Badge = "нужен TUN", NeedsVpn = true },
            new ProfileDef { Id = "warframe", Title = "Warframe", Text = "Лаунчер и обновления.", Badge = "обход DPI" },
            new ProfileDef { Id = "minecraft", Title = "Minecraft", Text = "Серверы и Realms.", Badge = "обход DPI" },
            new ProfileDef { Id = "roblox", Title = "Roblox", Text = "Игра и студия.", Badge = "обход DPI" },
            new ProfileDef { Id = "obs", Title = "OBS", Text = "Стрим на Twitch/YouTube: нужен стабильный аплоад.", Badge = "нужен VPN", NeedsVpn = true },
        };

        public static ProfileDef Find(string id)
        {
            foreach (var profile in All)
            {
                if (profile.Id == id) return profile;
            }
            return null;
        }
    }
}
