using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace ZapretNative
{
    /// <summary>Снимок config.json для «машины времени».</summary>
    public sealed class ConfigSnapshot
    {
        public string Path = "";
        public DateTime At;
        public long Size;
    }

    /// <summary>
    /// Машина времени настроек: при каждом сохранении (не чаще раза в 45 секунд)
    /// кладём копию config.json в data\history. Можно посмотреть отличия и вернуть
    /// любой из последних снимков.
    /// </summary>
    public static class ConfigHistory
    {
        public const int MaxSnapshots = 20;
        private static DateTime _lastCapture = DateTime.MinValue;
        private static readonly object _gate = new object();

        /// <summary>Сбросить ограничение частоты (для самопроверки).</summary>
        public static void ResetThrottle()
        {
            _lastCapture = DateTime.MinValue;
        }

        public static string Folder(string dataDir)
        {
            return Path.Combine(dataDir, "history");
        }

        public static void Capture(string configPath, string dataDir)
        {
            try
            {
                lock (_gate)
                {
                    if (!File.Exists(configPath)) return;
                    if ((DateTime.Now - _lastCapture).TotalSeconds < 45) return;
                    var folder = Folder(dataDir);
                    Directory.CreateDirectory(folder);
                    var bytes = File.ReadAllBytes(configPath);
                    var entries = List(dataDir);
                    if (entries.Count > 0 && entries[0].Size == bytes.Length && SameContent(entries[0].Path, bytes)) return;
                    var path = Path.Combine(folder, "config-" + DateTime.Now.ToString("yyyyMMdd-HHmmss-fff") + ".json");
                    int suffix = 1;
                    while (File.Exists(path))
                    {
                        path = Path.Combine(folder, "config-" + DateTime.Now.ToString("yyyyMMdd-HHmmss-fff") + "-" + suffix + ".json");
                        suffix++;
                    }
                    File.WriteAllBytes(path, bytes);
                    _lastCapture = DateTime.Now;
                    Trim(dataDir);
                }
            }
            catch
            {
            }
        }

        private static bool SameContent(string path, byte[] bytes)
        {
            try
            {
                var other = File.ReadAllBytes(path);
                if (other.Length != bytes.Length) return false;
                for (int i = 0; i < bytes.Length; i++)
                {
                    if (other[i] != bytes[i]) return false;
                }
                return true;
            }
            catch
            {
                return false;
            }
        }

        public static List<ConfigSnapshot> List(string dataDir)
        {
            var result = new List<ConfigSnapshot>();
            try
            {
                var folder = Folder(dataDir);
                if (!Directory.Exists(folder)) return result;
                foreach (var file in Directory.GetFiles(folder, "config-*.json"))
                {
                    var info = new FileInfo(file);
                    result.Add(new ConfigSnapshot { Path = file, At = info.LastWriteTime, Size = info.Length });
                }
                result.Sort(delegate (ConfigSnapshot a, ConfigSnapshot b)
                {
                    var byTime = b.At.CompareTo(a.At);
                    if (byTime != 0) return byTime;
                    return string.Compare(b.Path, a.Path, StringComparison.OrdinalIgnoreCase);
                });
            }
            catch
            {
            }
            return result;
        }

        private static void Trim(string dataDir)
        {
            var entries = List(dataDir);
            for (int i = MaxSnapshots; i < entries.Count; i++)
            {
                try { File.Delete(entries[i].Path); } catch { }
            }
        }

        public static bool Restore(string snapshotPath, string configPath, out string error)
        {
            error = "";
            try
            {
                File.Copy(snapshotPath, configPath, true);
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        /// <summary>Короткое описание отличий снимка от текущего файла.</summary>
        public static string Diff(string snapshotPath, string configPath)
        {
            try
            {
                var oldLines = File.ReadAllLines(snapshotPath, Encoding.UTF8);
                var newLines = File.ReadAllLines(configPath, Encoding.UTF8);
                int changed = 0;
                var keys = new List<string>();
                int max = Math.Min(oldLines.Length, newLines.Length);
                for (int i = 0; i < max; i++)
                {
                    if (!string.Equals(oldLines[i], newLines[i], StringComparison.Ordinal))
                    {
                        changed++;
                        var key = Key(oldLines[i], newLines[i]);
                        if (key.Length > 0 && !keys.Contains(key)) keys.Add(key);
                    }
                }
                changed += Math.Abs(oldLines.Length - newLines.Length);
                if (changed == 0) return "без изменений";
                var text = "отличий: " + changed;
                if (keys.Count > 0)
                {
                    text += " (" + string.Join(", ", keys.GetRange(0, Math.Min(4, keys.Count)).ToArray()) + ")";
                }
                return text;
            }
            catch
            {
                return "";
            }
        }

        private static string Key(string left, string right)
        {
            foreach (var line in new string[] { left, right })
            {
                var text = (line ?? "").Trim();
                var quote = text.IndexOf('"');
                if (quote >= 0)
                {
                    var end = text.IndexOf('"', quote + 1);
                    if (end > quote) return text.Substring(quote + 1, end - quote - 1);
                }
            }
            return "";
        }
    }
}
