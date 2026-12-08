using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace ZapretNative
{
    /// <summary>Разобранная команда запуска winws2 из .bat-пресета.</summary>
    public sealed class PresetCommand
    {
        public string Exe;
        public string Args;
        public string Error;

        public bool Ok
        {
            get { return string.IsNullOrEmpty(Error); }
        }
    }

    /// <summary>
    /// Разбирает .bat-пресет и достаёт из него готовую команду winws2: так
    /// программа может запускать движок напрямую, видеть точные аргументы,
    /// перехватывать его вывод и добавлять свои аргументы.
    /// </summary>
    public static class PresetParser
    {
        public static PresetCommand Parse(string zapretDir, string preset)
        {
            var result = new PresetCommand();
            if (string.IsNullOrEmpty(zapretDir) || string.IsNullOrEmpty(preset))
            {
                result.Error = "не задана папка zapret или пресет";
                return result;
            }
            var bat = Path.Combine(zapretDir, preset);
            if (!File.Exists(bat))
            {
                result.Error = "пресет не найден: " + preset;
                return result;
            }
            string joined;
            try
            {
                joined = JoinWinwsLine(File.ReadAllLines(bat, Encoding.UTF8));
            }
            catch (Exception ex)
            {
                result.Error = "не удалось прочитать пресет: " + ex.Message;
                return result;
            }
            if (string.IsNullOrEmpty(joined))
            {
                result.Error = "в пресете не найдена строка winws2.exe";
                return result;
            }
            var exeName = "winws2.exe";
            int index = joined.IndexOf("winws2.exe", StringComparison.OrdinalIgnoreCase);
            if (index < 0)
            {
                exeName = "winws.exe";
                index = joined.IndexOf("winws.exe", StringComparison.OrdinalIgnoreCase);
                if (index < 0)
                {
                    result.Error = "в пресете не найден winws";
                    return result;
                }
            }
            var args = joined.Substring(index + exeName.Length).Trim();
            // после имени exe в .bat остаётся закрывающая кавычка: "winws2.exe" --wf-...
            args = args.TrimStart(new char[] { '"', ' ' });
            var variables = ProbeVariables(zapretDir);
            args = Expand(args, zapretDir, variables, result);
            if (!result.Ok) return result;
            var exe = Path.Combine(zapretDir, "bin", exeName);
            if (!File.Exists(exe))
            {
                result.Error = "не найден " + exeName;
                return result;
            }
            result.Exe = exe;
            result.Args = args;
            return result;
        }

        /// <summary>Склеивает строки начиная с той, где упомянут winws, с учётом ^.</summary>
        private static string JoinWinwsLine(string[] lines)
        {
            var builder = new StringBuilder();
            bool capture = false;
            foreach (var raw in lines)
            {
                var line = (raw ?? "").Trim();
                if (line.Length == 0) continue;
                if (line.StartsWith("::") || line.StartsWith("rem ", StringComparison.OrdinalIgnoreCase)) continue;
                if (!capture)
                {
                    // «winws2.exe» не содержит подстроку «winws.exe», поэтому ищем оба имени.
                    if (line.IndexOf("winws2.exe", StringComparison.OrdinalIgnoreCase) < 0 &&
                        line.IndexOf("winws.exe", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    capture = true;
                }
                bool continued = line.EndsWith("^");
                if (continued) line = line.Substring(0, line.Length - 1).TrimEnd();
                if (builder.Length > 0) builder.Append(' ');
                builder.Append(line);
                if (!continued) break;
            }
            return builder.ToString();
        }

        /// <summary>Значения переменных, которые пресет берёт из service.bat.</summary>
        private static Dictionary<string, string> ProbeVariables(string zapretDir)
        {
            var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                var script = Path.Combine(Path.GetTempPath(), "zapret-vars-" + Guid.NewGuid().ToString("N") + ".cmd");
                var text = new StringBuilder();
                text.AppendLine("@echo off");
                text.AppendLine("cd /d \"" + zapretDir + "\"");
                text.AppendLine("call service.bat load_youtube_ws >nul 2>&1");
                text.AppendLine("call service.bat load_game_filter >nul 2>&1");
                text.AppendLine("set YoutubeWSOptions");
                text.AppendLine("set YoutubeWSProfile");
                text.AppendLine("set GameFilterTCP");
                text.AppendLine("set GameFilterUDP");
                text.AppendLine("set GameFilter");
                File.WriteAllText(script, text.ToString(), Encoding.Default);
                try
                {
                    var info = new ProcessStartInfo
                    {
                        FileName = Environment.GetEnvironmentVariable("ComSpec") ?? "cmd.exe",
                        Arguments = "/c \"" + script + "\"",
                        UseShellExecute = false,
                        CreateNoWindow = true,
                        RedirectStandardOutput = true,
                        WorkingDirectory = zapretDir
                    };
                    using (var process = Process.Start(info))
                    {
                        if (process != null)
                        {
                            string output = process.StandardOutput.ReadToEnd();
                            process.WaitForExit(6000);
                            foreach (var line in output.Split('\n'))
                            {
                                var value = line.Trim();
                                int eq = value.IndexOf('=');
                                if (eq <= 0) continue;
                                var name = value.Substring(0, eq).Trim();
                                var data = value.Substring(eq + 1).Trim();
                                if (name.Length > 0) map[name] = data;
                            }
                        }
                    }
                }
                finally
                {
                    try { File.Delete(script); } catch { }
                }
            }
            catch
            {
            }
            return map;
        }

        /// <summary>Подставляет переменные пресета; неизвестные считает ошибкой.</summary>
        private static string Expand(string args, string zapretDir, Dictionary<string, string> variables, PresetCommand result)
        {
            var root = Path.GetFullPath(zapretDir).TrimEnd('\\');
            var text = args;
            text = Replace(text, "%~dp0", root + "\\");
            text = Replace(text, "%BIN%", root + "\\bin\\");
            text = Replace(text, "%LISTS%", root + "\\lists\\");
            text = Replace(text, "%LUA%", root + "\\lua\\");
            text = Replace(text, "%GameFilterTCP%", Value(variables, "GameFilterTCP", "12"));
            text = Replace(text, "%GameFilterUDP%", Value(variables, "GameFilterUDP", "12"));
            text = Replace(text, "%GameFilter%", Value(variables, "GameFilter", "12"));
            text = Replace(text, "%YoutubeWSOptions%", Value(variables, "YoutubeWSOptions", ""));
            text = Replace(text, "%YoutubeWSProfile%", Value(variables, "YoutubeWSProfile", ""));
            int open = text.IndexOf('%');
            if (open >= 0)
            {
                int close = text.IndexOf('%', open + 1);
                if (close > open)
                {
                    var name = text.Substring(open + 1, close - open - 1);
                    if (name.Length > 0 && name.IndexOf(' ') < 0 && name.IndexOf('"') < 0 && name.IndexOf('\\') < 0)
                    {
                        result.Error = "прямой запуск не поддерживается: неизвестная переменная %" + name + "%";
                        return args;
                    }
                }
            }
            // двойные пробелы после подстановок выглядят неряшливо в журнале
            while (text.IndexOf("  ", StringComparison.Ordinal) >= 0) text = text.Replace("  ", " ");
            return text;
        }

        private static string Value(Dictionary<string, string> map, string name, string fallback)
        {
            string value;
            return map.TryGetValue(name, out value) && value.Length > 0 ? value : fallback;
        }

        private static string Replace(string text, string from, string to)
        {
            return text.Replace(from, to);
        }
    }
}
