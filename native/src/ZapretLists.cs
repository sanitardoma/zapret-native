using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace ZapretNative
{
    /// <summary>
    /// Списки zapret и блокировка QUIC: старая версия программы дописывала домены
    /// YouTube/Discord в list-general-user.txt, list-google.txt и list-general.txt,
    /// а переключатель QUIC создавал правила брандмауэра. В нативной версии это
    /// было не реализовано, поэтому правила пресета срабатывали иначе.
    /// </summary>
    public static class ZapretLists
    {
        /// <summary>Домены, которые старая версия гарантированно держала в списках.</summary>
        public static readonly string[] Domains = new string[]
        {
            "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be",
            "youtube-nocookie.com", "ytimg.com", "i.ytimg.com", "i9.ytimg.com", "s.ytimg.com",
            "googlevideo.com", "redirector.googlevideo.com", "manifest.googlevideo.com",
            "youtubei.googleapis.com", "youtube.googleapis.com", "jnn-pa.googleapis.com", "www.googleapis.com",
            "clients1.google.com", "clients2.google.com", "clients3.google.com", "clients4.google.com", "clients6.google.com",
            "yt3.ggpht.com", "yt4.ggpht.com", "ggpht.com",
            "yt3.googleusercontent.com", "lh3.googleusercontent.com", "googleusercontent.com",
            "gvt1.com", "gvt2.com", "wide-youtube.l.google.com", "yt-video-upload.l.google.com",
            "withyoutube.com", "youtubegaming.com", "youtubeeducation.com", "youtubekids.com",
            "contribution.usercontent.google.com", "usercontent.google.com",
            "discord.com", "discordapp.com", "discord.gg", "discord.media", "discordapp.net",
            "discordcdn.com", "gateway.discord.gg", "status.discord.com",
            "cdn.discordapp.com", "media.discordapp.net", "updates.discord.com",
            "ptb.discord.com", "canary.discord.com", "stable.dl2.discordapp.net",
            "telegram.org", "web.telegram.org", "t.me", "telegram.me", "core.telegram.org",
            "tdesktop.com", "telegram-cdn.org", "cdn-telegram.org", "telegram.dog"
        };

        /// <summary>
        /// Дописывает недостающие домены в три списка, которые читает пресет.
        /// Существующие строки и комментарии не трогает, возвращает число добавленных.
        /// </summary>
        public static int EnsureDomains(AppConfig cfg, Journal log)
        {
            if (cfg == null || string.IsNullOrEmpty(cfg.ZapretDir)) return 0;
            var lists = Path.Combine(cfg.ZapretDir, "lists");
            if (!Directory.Exists(lists)) return 0;
            var files = new string[]
            {
                Path.Combine(lists, "list-general-user.txt"),
                Path.Combine(lists, "list-google.txt"),
                Path.Combine(lists, "list-general.txt")
            };
            int added = 0;
            foreach (var file in files)
            {
                if (!File.Exists(file)) continue;
                try
                {
                    var existing = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    foreach (var line in File.ReadAllLines(file, Encoding.UTF8))
                    {
                        var text = line.Trim();
                        if (text.Length == 0 || text.StartsWith("#")) continue;
                        existing.Add(text);
                    }
                    var missing = new List<string>();
                    foreach (var domain in Domains)
                    {
                        if (existing.Add(domain)) missing.Add(domain);
                    }
                    if (missing.Count == 0) continue;
                    var builder = new StringBuilder();
                    var info = new FileInfo(file);
                    if (info.Length > 0) builder.Append("\r\n");
                    builder.Append(string.Join("\r\n", missing.ToArray())).Append("\r\n");
                    File.AppendAllText(file, builder.ToString(), new UTF8Encoding(false));
                    added += missing.Count;
                    if (log != null) log.Info("В " + Path.GetFileName(file) + " дописано доменов: " + missing.Count);
                }
                catch (Exception ex)
                {
                    if (log != null) log.Warn("Не удалось обновить " + Path.GetFileName(file) + ": " + ex.Message);
                }
            }
            return added;
        }


        /// <summary>Состояние ipset-all.txt: loaded, stub, empty, missing.</summary>
        public static string IpsetState(string zapretDir)
        {
            try
            {
                var file = Path.Combine(zapretDir, "lists", "ipset-all.txt");
                if (!File.Exists(file)) return "missing";
                var lines = File.ReadAllLines(file, Encoding.UTF8);
                if (lines.Length == 0) return "empty";
                if (lines.Length <= 2 && File.ReadAllText(file, Encoding.UTF8).IndexOf("203.0.113.113", StringComparison.Ordinal) >= 0) return "stub";
                return "loaded";
            }
            catch
            {
                return "unknown";
            }
        }

        /// <summary>Вернуть полный ipset из ipset-all.txt.backup (заглушку сохраняем рядом).</summary>
        public static bool RestoreIpset(string zapretDir, out string error)
        {
            error = "";
            try
            {
                var lists = Path.Combine(zapretDir, "lists");
                var file = Path.Combine(lists, "ipset-all.txt");
                var backup = file + ".backup";
                if (!File.Exists(backup))
                {
                    error = "нет файла ipset-all.txt.backup";
                    return false;
                }
                if (File.Exists(file)) File.Copy(file, file + ".stub-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"), true);
                File.Copy(backup, file, true);
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        /// <summary>Добавить домен в пользовательский список. Возвращает false, если он уже есть.</summary>
        public static bool AddDomain(string zapretDir, string domain, out string error)
        {
            error = "";
            domain = NormalizeDomain(domain);
            if (domain == null)
            {
                error = "недопустимый домен";
                return false;
            }
            try
            {
                var file = Path.Combine(zapretDir, "lists", "list-general-user.txt");
                if (!File.Exists(file)) File.WriteAllText(file, "", new UTF8Encoding(false));
                foreach (var line in File.ReadAllLines(file, Encoding.UTF8))
                {
                    if (string.Equals(line.Trim(), domain, StringComparison.OrdinalIgnoreCase))
                    {
                        error = "домен уже есть в списке";
                        return false;
                    }
                }
                File.AppendAllText(file, domain + "\r\n", new UTF8Encoding(false));
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        /// <summary>Удалить домен из пользовательского списка.</summary>
        public static bool RemoveDomain(string zapretDir, string domain, out string error)
        {
            error = "";
            domain = NormalizeDomain(domain);
            if (domain == null)
            {
                error = "недопустимый домен";
                return false;
            }
            try
            {
                var file = Path.Combine(zapretDir, "lists", "list-general-user.txt");
                if (!File.Exists(file))
                {
                    error = "список не найден";
                    return false;
                }
                var lines = new List<string>();
                bool removed = false;
                foreach (var line in File.ReadAllLines(file, Encoding.UTF8))
                {
                    if (string.Equals(line.Trim(), domain, StringComparison.OrdinalIgnoreCase))
                    {
                        removed = true;
                        continue;
                    }
                    lines.Add(line);
                }
                if (!removed)
                {
                    error = "домена нет в списке";
                    return false;
                }
                File.WriteAllLines(file, lines.ToArray(), new UTF8Encoding(false));
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        /// <summary>Проверка домена: буквы, цифры, дефис, точки; минимум одна точка.</summary>
        public static string NormalizeDomain(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return null;
            var text = raw.Trim().ToLowerInvariant();
            if (text.Length < 4 || text.Length > 253) return null;
            if (text.IndexOf('.') < 0) return null;
            foreach (var symbol in text)
            {
                bool ok = (symbol >= 'a' && symbol <= 'z') || (symbol >= '0' && symbol <= '9') || symbol == '.' || symbol == '-';
                if (!ok) return null;
            }
            if (text.StartsWith(".") || text.EndsWith(".") || text.IndexOf("..") >= 0) return null;
            foreach (var label in text.Split('.'))
            {
                if (label.Length == 0 || label.Length > 63) return null;
                if (label.StartsWith("-") || label.EndsWith("-")) return null;
            }
            return text;
        }
    }
    /// <summary>
    /// Блокировка QUIC (UDP 443) для браузеров правилами брандмауэра: без неё
    /// браузеры и Discord уходят в QUIC, который обход не всегда пробивает.
    /// </summary>
    public static class QuicBlock
    {
        private const string RulePrefix = "ZapretNative Block QUIC";

        public static List<string> BrowserPaths()
        {
            var result = new List<string>();
            var programFiles = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            var programFilesX86 = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86);
            var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            Add(result, Path.Combine(programFiles, @"Google\Chrome\Application\chrome.exe"));
            Add(result, Path.Combine(programFilesX86, @"Google\Chrome\Application\chrome.exe"));
            Add(result, Path.Combine(localAppData, @"Google\Chrome\Application\chrome.exe"));
            Add(result, Path.Combine(programFilesX86, @"Microsoft\Edge\Application\msedge.exe"));
            Add(result, Path.Combine(programFiles, @"Microsoft\Edge\Application\msedge.exe"));
            Add(result, Path.Combine(programFiles, @"Mozilla Firefox\firefox.exe"));
            Add(result, Path.Combine(programFilesX86, @"Mozilla Firefox\firefox.exe"));
            Add(result, Path.Combine(programFiles, @"Yandex\YandexBrowser\Application\browser.exe"));
            Add(result, Path.Combine(programFilesX86, @"Yandex\YandexBrowser\Application\browser.exe"));
            Add(result, Path.Combine(localAppData, @"Yandex\YandexBrowser\Application\browser.exe"));
            Add(result, Path.Combine(programFiles, @"Opera\opera.exe"));
            Add(result, Path.Combine(localAppData, @"Programs\Opera\opera.exe"));
            return result;
        }

        private static void Add(List<string> list, string path)
        {
            try
            {
                if (File.Exists(path)) list.Add(path);
            }
            catch
            {
            }
        }
        /// <summary>Пути клиентов Discord (включая PTB и Canary).</summary>
        public static List<string> DiscordPaths()
        {
            var result = new List<string>();
            var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            foreach (var folder in new string[] { "Discord", "DiscordPTB", "DiscordCanary" })
            {
                var root = Path.Combine(local, folder);
                try
                {
                    if (!Directory.Exists(root)) continue;
                    var directories = Directory.GetDirectories(root, "app-*");
                    Array.Sort(directories);
                    for (int i = directories.Length - 1; i >= 0; i--)
                    {
                        var exe = Path.Combine(directories[i], "Discord.exe");
                        if (File.Exists(exe)) { result.Add(exe); break; }
                    }
                }
                catch
                {
                }
            }
            return result;
        }

        /// <summary>Включить или снять правила; возвращает число созданных правил.</summary>
        public static int Apply(bool enabled, bool includeDiscord, Journal log)
        {
            Remove(log);
            if (!enabled) return 0;
            int added = 0;
            var paths = BrowserPaths();
            if (includeDiscord) paths.AddRange(DiscordPaths());
            foreach (var path in paths)
            {
                var name = RulePrefix + " - " + Path.GetFileName(path);
                string output;
                var args = "advfirewall firewall add rule name=\"" + name + "\" dir=out action=block protocol=udp remoteport=443 program=\"" + path + "\" enable=yes";
                if (ConfigStore.RunTool("netsh.exe", args, out output)) added++;
                else if (log != null) log.Warn("QUIC-блок: правило не создано для " + Path.GetFileName(path));
            }
            if (added == 0 && log != null) log.Warn("QUIC-блок: браузеры не найдены или нужны права администратора");
            else if (log != null) log.Info("QUIC-блок включён, правил: " + added);
            return added;
        }

        public static void Remove(Journal log)
        {
            string output;
            ConfigStore.RunTool("netsh.exe", "advfirewall firewall delete rule name=\"" + RulePrefix + "*\"", out output);
        }

        /// <summary>Есть ли сейчас правило блокировки QUIC.</summary>
        public static bool Active()
        {
            string output;
            if (!ConfigStore.RunTool("netsh.exe", "advfirewall firewall show rule name=\"" + RulePrefix + " - chrome.exe\"", out output)) return false;
            return output.IndexOf("chrome.exe", StringComparison.OrdinalIgnoreCase) >= 0;
        }
    }

    /// <summary>Перезапуск клиента Discord: сбрасывает застрявшие RTC/QUIC-сессии.</summary>
    public static class DiscordClient
    {
        public static bool Restart(Journal log)
        {
            int stopped = 0;
            foreach (var process in Process.GetProcessesByName("Discord"))
            {
                try
                {
                    process.Kill();
                    stopped++;
                }
                catch
                {
                }
                finally
                {
                    try { process.Dispose(); } catch { }
                }
            }
            var update = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Discord\Update.exe");
            if (!File.Exists(update))
            {
                if (log != null) log.Warn("Discord не найден (нет Update.exe) — перезапустите вручную");
                return false;
            }
            try
            {
                Process.Start(new ProcessStartInfo
                {
                    FileName = update,
                    Arguments = "--processStart Discord.exe",
                    UseShellExecute = true,
                    WorkingDirectory = Path.GetDirectoryName(update)
                });
                if (log != null) log.Info("Discord перезапущен (закрыто процессов: " + stopped + ")");
                return true;
            }
            catch (Exception ex)
            {
                if (log != null) log.Error("Не удалось перезапустить Discord: " + ex.Message);
                return false;
            }
        }
    }
}
