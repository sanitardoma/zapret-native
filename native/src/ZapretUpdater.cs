using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

namespace ZapretNative
{
    /// <summary>
    /// Проверка и установка обновлений zapret: скачиваем релиз с GitHub,
    /// распаковываем рядом, переносим пользовательские списки и переключаем папку.
    /// При любой ошибке остаёмся на старой папке.
    /// </summary>
    public static class ZapretUpdater
    {
        private const string VersionUrl = "https://raw.githubusercontent.com/Flowseal/zapret-discord-youtube/main/.service/version.txt";
        private const string ReleaseApi = "https://api.github.com/repos/Flowseal/zapret-discord-youtube/releases/latest";

        /// <summary>Локальная версия из service.bat (LOCAL_VERSION=x.y.z).</summary>
        public static string LocalVersion(string zapretDir)
        {
            try
            {
                if (string.IsNullOrEmpty(zapretDir)) return "";
                var file = Path.Combine(zapretDir, "service.bat");
                if (!File.Exists(file)) return "";
                foreach (var line in File.ReadAllLines(file, Encoding.UTF8))
                {
                    var text = line.Trim();
                    if (!text.StartsWith("set", StringComparison.OrdinalIgnoreCase)) continue;
                    if (text.IndexOf("LOCAL_VERSION", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    int eq = text.IndexOf('=');
                    if (eq < 0) continue;
                    return text.Substring(eq + 1).Trim().Trim('"').Trim();
                }
            }
            catch
            {
            }
            return "";
        }

        /// <summary>Версия с GitHub; пустая строка — не удалось получить.</summary>
        public static async Task<string> LatestVersionAsync(int timeoutSeconds)
        {
            try
            {
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromSeconds(Math.Max(3, timeoutSeconds));
                    client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ZapretNative/" + App.Version);
                    var text = await client.GetStringAsync(VersionUrl).ConfigureAwait(false);
                    return (text ?? "").Trim();
                }
            }
            catch
            {
                return "";
            }
        }

        /// <summary>
        /// Скачать и распаковать последний релиз рядом с текущей папкой zapret.
        /// Возвращает путь новой папки (или пустую строку при ошибке).
        /// </summary>
        public static string DownloadAndPrepare(string currentDir, out string error, Action<string> log)
        {
            error = "";
            var tempZip = Path.Combine(Path.GetTempPath(), "zapret-update-" + Guid.NewGuid().ToString("N") + ".zip");
            try
            {
                string json;
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromSeconds(60);
                    client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ZapretNative/" + App.Version);
                    json = client.GetStringAsync(ReleaseApi).GetAwaiter().GetResult();
                }
                var tag = JsonValue(json, "tag_name");
                var url = ZipAsset(json);
                if (string.IsNullOrEmpty(url))
                {
                    error = "в релизе нет zip-архива";
                    return "";
                }
                if (log != null) log("Скачивание zapret " + tag + ": " + url);
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromMinutes(10);
                    var bytes = client.GetByteArrayAsync(url).GetAwaiter().GetResult();
                    File.WriteAllBytes(tempZip, bytes);
                }
                if (new FileInfo(tempZip).Length < 100000)
                {
                    error = "архив подозрительно маленький";
                    return "";
                }
                // GitHub отдаёт digest ассета (sha256:...): сверяем архив, чтобы исключить подмену.
                string digest = ZipDigest(json);
                if (!string.IsNullOrEmpty(digest) && digest.StartsWith("sha256:", StringComparison.OrdinalIgnoreCase))
                {
                    string expected = digest.Substring("sha256:".Length).Trim();
                    string actual = HashUtil.Sha256File(tempZip);
                    if (!string.Equals(actual, expected, StringComparison.OrdinalIgnoreCase))
                    {
                        error = "SHA-256 архива не совпал с релизом — скачивание отклонено";
                        return "";
                    }
                    if (log != null) log("SHA-256 архива совпал с релизом");
                }
                var parent = Directory.GetParent(currentDir.TrimEnd('\\'));
                if (parent == null)
                {
                    error = "не удалось определить папку для установки";
                    return "";
                }
                var safeTag = SafeTag(tag);
                if (safeTag.Length == 0)
                {
                    error = "некорректный тег релиза";
                    return "";
                }
                var target = Path.Combine(parent.FullName, "zapret-discord-youtube-" + safeTag);
                if (string.Equals(Path.GetFullPath(target).TrimEnd('\\'), Path.GetFullPath(currentDir).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase))
                {
                    error = "эта версия уже установлена";
                    return "";
                }
                if (Directory.Exists(target)) Directory.Delete(target, true);
                Directory.CreateDirectory(target);
                string output;
                if (!ConfigStore.RunTool("powershell.exe", "-NoProfile -Command \"Expand-Archive -LiteralPath '" + tempZip.Replace("'", "''") + "' -DestinationPath '" + target.Replace("'", "''") + "' -Force\"", out output))
                {
                    error = "не удалось распаковать архив: " + output.Trim();
                    return "";
                }
                // распаковка может дать вложенную папку — поднимаем содержимое на уровень выше
                Flatten(target);
                if (!File.Exists(Path.Combine(target, "service.bat")))
                {
                    error = "в архиве нет service.bat";
                    return "";
                }
                MigrateUserLists(currentDir, target, log);
                return target;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return "";
            }
            finally
            {
                try { if (File.Exists(tempZip)) File.Delete(tempZip); } catch { }
            }
        }

        /// <summary>Тег релиза -> безопасное имя папки (буквы, цифры, точка, дефис, подчёркивание).</summary>
        public static string SafeTag(string tag)
        {
            if (string.IsNullOrEmpty(tag)) return "new";
            var text = tag.Trim().TrimStart('v', 'V');
            var builder = new StringBuilder();
            foreach (var symbol in text)
            {
                if (char.IsLetterOrDigit(symbol) || symbol == '.' || symbol == '-' || symbol == '_') builder.Append(symbol);
            }
            var result = builder.ToString().Trim('.', '-', '_');
            if (result.Length == 0 || result.Length > 40 || result.IndexOf("..") >= 0) return "";
            return result;
        }

        private static string JsonValue(string json, string key)
        {
            try
            {
                var marker = "\"" + key + "\"";
                int index = json.IndexOf(marker, StringComparison.Ordinal);
                if (index < 0) return "";
                index = json.IndexOf(':', index + marker.Length);
                if (index < 0) return "";
                int first = json.IndexOf('"', index);
                if (first < 0) return "";
                int second = json.IndexOf('"', first + 1);
                if (second < 0) return "";
                return json.Substring(first + 1, second - first - 1);
            }
            catch
            {
                return "";
            }
        }

        /// <summary>Первый zip-ассет релиза, иначе zipball.</summary>
        /// <summary>digest zip-ассета из release JSON GitHub (sha256:...), если он есть.</summary>
        private static string ZipDigest(string json)
        {
            try
            {
                var serializer = new JavaScriptSerializer();
                var root = serializer.Deserialize<Dictionary<string, object>>(json);
                if (root == null || !root.ContainsKey("assets")) return "";
                var assets = root["assets"] as object[];
                if (assets == null) return "";
                foreach (var item in assets)
                {
                    var asset = item as Dictionary<string, object>;
                    if (asset == null) continue;
                    string url = Convert.ToString(asset.ContainsKey("browser_download_url") ? asset["browser_download_url"] : "");
                    if (!url.EndsWith(".zip", StringComparison.OrdinalIgnoreCase)) continue;
                    return Convert.ToString(asset.ContainsKey("digest") ? asset["digest"] : "");
                }
            }
            catch
            {
            }
            return "";
        }

        private static string ZipAsset(string json)
        {
            int index = 0;
            while (true)
            {
                index = json.IndexOf("browser_download_url", index, StringComparison.Ordinal);
                if (index < 0) break;
                int first = json.IndexOf('"', index + "browser_download_url".Length);
                if (first < 0) break;
                int second = json.IndexOf('"', first + 1);
                if (second < 0) break;
                var url = json.Substring(first + 1, second - first - 1);
                if (url.EndsWith(".zip", StringComparison.OrdinalIgnoreCase)) return url;
                index = second;
            }
            return JsonValue(json, "zipball_url");
        }

        private static void Flatten(string target)
        {
            try
            {
                if (File.Exists(Path.Combine(target, "service.bat"))) return;
                var directories = Directory.GetDirectories(target);
                if (directories.Length != 1) return;
                foreach (var entry in Directory.GetFileSystemEntries(directories[0]))
                {
                    var name = Path.GetFileName(entry);
                    var destination = Path.Combine(target, name);
                    if (Directory.Exists(entry)) Directory.Move(entry, destination);
                    else File.Move(entry, destination);
                }
                try { Directory.Delete(directories[0], true); } catch { }
            }
            catch
            {
            }
        }

        /// <summary>Переносим пользовательские списки и включённые режимы в новую папку.</summary>
        private static void MigrateUserLists(string oldDir, string newDir, Action<string> log)
        {
            if (string.IsNullOrEmpty(oldDir) || !Directory.Exists(oldDir)) return;
            var oldLists = Path.Combine(oldDir, "lists");
            var newLists = Path.Combine(newDir, "lists");
            if (!Directory.Exists(oldLists) || !Directory.Exists(newLists)) return;
            foreach (var name in new string[] { "list-general-user.txt", "list-exclude-user.txt", "ipset-exclude-user.txt", "list-vpn-only.txt" })
            {
                try
                {
                    var source = Path.Combine(oldLists, name);
                    if (!File.Exists(source)) continue;
                    if (new FileInfo(source).Length < 2) continue;
                    File.Copy(source, Path.Combine(newLists, name), true);
                }
                catch (Exception ex)
                {
                    if (log != null) log("Не удалось перенести " + name + ": " + ex.Message);
                }
            }
            try
            {
                var oldUtils = Path.Combine(oldDir, "utils");
                var newUtils = Path.Combine(newDir, "utils");
                if (Directory.Exists(oldUtils) && Directory.Exists(newUtils))
                {
                    foreach (var file in Directory.GetFiles(oldUtils, "*.enabled"))
                    {
                        File.Copy(file, Path.Combine(newUtils, Path.GetFileName(file)), true);
                    }
                }
            }
            catch
            {
            }
        }
    }
}
