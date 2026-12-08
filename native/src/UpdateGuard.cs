using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

namespace ZapretNative
{
    /// <summary>Состояние защиты от плохого обновления.</summary>
    public sealed class UpdateState
    {
        public int Crashes { get; set; }
        public DateTime InstalledAt { get; set; }
        public string Previous { get; set; }
    }

    /// <summary>
    /// Защита от «плохого» обновления программы: при установке предыдущий exe
    /// копируется в data\previous, а в data\update-state.json ставится счётчик.
    /// Каждый запуск до подтверждения «здоровья» увеличивает счётчик; после
    /// трёх таких запусков программа откатывается на предыдущий exe.
    /// Подтверждение — 30 секунд нормальной работы.
    /// </summary>
    public static class UpdateGuard
    {
        public const int MaxCrashes = 3;

        public static string StatePath(string dataDir)
        {
            return Path.Combine(dataDir, "update-state.json");
        }

        public static string PreviousExe(string dataDir)
        {
            return Path.Combine(dataDir, "previous", "ZapretNative.exe");
        }

        public static bool ShouldRollback(int crashes, bool hasPrevious)
        {
            return crashes >= MaxCrashes && hasPrevious;
        }

        /// <summary>Перед подменой exe: сохранить текущий и обнулить счётчик.</summary>
        public static bool Arm(string dataDir, string selfPath)
        {
            try
            {
                var folder = Path.Combine(dataDir, "previous");
                Directory.CreateDirectory(folder);
                File.Copy(selfPath, PreviousExe(dataDir), true);
                WriteState(dataDir, new UpdateState { Crashes = 0, Previous = PreviousExe(dataDir), InstalledAt = DateTime.Now });
                return true;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>
        /// Вызывается при старте. true — инициирован откат, процесс должен выйти.
        /// </summary>
        public static bool OnStart(string dataDir, string selfPath, out string message)
        {
            message = "";
            var state = ReadState(dataDir);
            if (state == null) return false;
            // Состояние старше суток считаем забытым: иначе три быстрых перезапуска
            // через неделю дадут ложный откат.
            if (state.InstalledAt != default(DateTime) && (DateTime.Now - state.InstalledAt).TotalHours > 24)
            {
                MarkHealthy(dataDir);
                return false;
            }
            state.Crashes++;
            WriteState(dataDir, state);
            if (!ShouldRollback(state.Crashes, File.Exists(state.Previous)))
            {
                message = "Новая версия ещё не подтвердила работу (" + state.Crashes + " из " + MaxCrashes + ")";
                return false;
            }
            message = "Новая версия не запустилась " + state.Crashes + " раз — откатываюсь на предыдущую";
            return RunRollback(dataDir, state.Previous, selfPath);
        }

        /// <summary>30 секунд нормальной работы: защита снимается.</summary>
        public static void MarkHealthy(string dataDir)
        {
            try
            {
                var path = StatePath(dataDir);
                if (File.Exists(path)) File.Delete(path);
            }
            catch
            {
            }
        }

        public static UpdateState ReadState(string dataDir)
        {
            try
            {
                var path = StatePath(dataDir);
                if (!File.Exists(path)) return null;
                var json = File.ReadAllText(path, Encoding.UTF8);
                var state = new JavaScriptSerializer().Deserialize<UpdateState>(json);
                return state;
            }
            catch
            {
                return null;
            }
        }

        private static void WriteState(string dataDir, UpdateState state)
        {
            try
            {
                Directory.CreateDirectory(dataDir);
                var json = new JavaScriptSerializer().Serialize(state);
                File.WriteAllText(StatePath(dataDir), json, new UTF8Encoding(false));
            }
            catch
            {
            }
        }

        private static bool RunRollback(string dataDir, string previous, string selfPath)
        {
            try
            {
                if (!File.Exists(previous)) return false;
                var script = Path.Combine(Path.GetTempPath(), "zapret-rollback.cmd");
                var text = new StringBuilder();
                text.AppendLine("@echo off");
                text.AppendLine("ping -n 3 127.0.0.1 >nul");
                text.AppendLine("copy /y \"" + previous + "\" \"" + selfPath + "\" >nul");
                text.AppendLine("start \"\" \"" + selfPath + "\"");
                text.AppendLine("del \"" + StatePath(dataDir) + "\" >nul 2>&1");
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
            catch
            {
                return false;
            }
        }
    }
}
