using System;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace ZapretNative
{
    /// <summary>
    /// Ручное обновление: новая версия кладётся в папку update рядом с exe.
    /// Программа показывает её и умеет подменить себя при перезапуске.
    /// </summary>
    public static class Updater
    {
        public static string UpdateDir
        {
            get { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "update"); }
        }

        public static string UpdateExe
        {
            get { return Path.Combine(UpdateDir, "ZapretNative.exe"); }
        }

        /// <summary>Версия из папки update, если она новее текущей; иначе null.</summary>
        public static string Available()
        {
            try
            {
                if (!File.Exists(UpdateExe)) return null;
                var info = FileVersionInfo.GetVersionInfo(UpdateExe);
                var version = info.FileVersion;
                if (string.IsNullOrEmpty(version)) return null;
                if (Compare(version, App.Version) <= 0) return null;
                return version;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// Подмена файла после выхода: отдельный cmd ждёт закрытия процесса,
        /// копирует новый exe и запускает его.
        /// </summary>
        public static bool Install(out string error)
        {
            error = "";
            try
            {
                if (!File.Exists(UpdateExe))
                {
                    error = "в папке update нет ZapretNative.exe";
                    return false;
                }
                var self = Process.GetCurrentProcess().MainModule.FileName;
                if (!ConfigStore.IsSafePath(self) || !ConfigStore.IsSafePath(UpdateExe))
                {
                    error = "путь содержит недопустимые символы";
                    return false;
                }
                // Откат на случай, если новая версия не запустится: сохраняем текущий exe.
                UpdateGuard.Arm(Path.Combine(Path.GetDirectoryName(self), "data"), self);
                var script = Path.Combine(Path.GetTempPath(), "zapret-update.cmd");
                var text = new StringBuilder();
                text.AppendLine("@echo off");
                text.AppendLine("ping -n 3 127.0.0.1 >nul");
                text.AppendLine("copy /y \"" + UpdateExe + "\" \"" + self + "\" >nul");
                text.AppendLine("start \"\" \"" + self + "\"");
                text.AppendLine("del \"" + UpdateExe + "\" >nul 2>&1");
                text.AppendLine("del \"%~f0\" >nul 2>&1");
                File.WriteAllText(script, text.ToString(), Encoding.Default);
                Process.Start(new ProcessStartInfo
                {
                    FileName = Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe",
                    Arguments = "/c \"" + script + "\"",
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                });
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        /// <summary>Сравнение версий вида 3.6.0 или 3.6.0.0.</summary>
        public static int Compare(string left, string right)
        {
            var a = Split(left);
            var b = Split(right);
            int count = Math.Max(a.Length, b.Length);
            for (int i = 0; i < count; i++)
            {
                int x = i < a.Length ? a[i] : 0;
                int y = i < b.Length ? b[i] : 0;
                if (x != y) return x < y ? -1 : 1;
            }
            return 0;
        }

        private static int[] Split(string text)
        {
            var parts = (text ?? "").Split('.');
            var result = new int[parts.Length];
            for (int i = 0; i < parts.Length; i++)
            {
                int value;
                int.TryParse(parts[i], out value);
                result[i] = value;
            }
            return result;
        }
    }
}
