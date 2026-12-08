using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace ZapretNative
{
    /// <summary>
    /// «Чёрный ящик»: кольцевой буфер последних записей журнала и состояния
    /// системы. При сбое (или по кнопке) сохраняется в один файл — по нему
    /// видно, что происходило за минуту до проблемы.
    /// </summary>
    public static class BlackBox
    {
        private const int Limit = 240;
        private static readonly List<LogLine> _lines = new List<LogLine>();
        private static readonly object _gate = new object();
        private static Func<string> _state;
        private static string _dir = "";

        public static void Bind(string directory, Func<string> state)
        {
            _dir = directory ?? "";
            _state = state;
        }

        public static void Attach(Journal log)
        {
            if (log == null) return;
            log.LineAdded += delegate (LogLine line) { Append(line); };
        }

        private static void Append(LogLine line)
        {
            if (line == null) return;
            lock (_gate)
            {
                _lines.Add(line);
                if (_lines.Count > Limit) _lines.RemoveRange(0, _lines.Count - Limit);
            }
        }

        public static List<LogLine> Snapshot()
        {
            lock (_gate)
            {
                return new List<LogLine>(_lines);
            }
        }

        /// <summary>Сохранить отчёт. Возвращает путь или пустую строку.</summary>
        public static string Dump(string reason, Exception error)
        {
            try
            {
                if (string.IsNullOrEmpty(_dir)) return "";
                Directory.CreateDirectory(_dir);
                var path = Path.Combine(_dir, "blackbox-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".txt");
                var builder = new StringBuilder();
                builder.AppendLine("Чёрный ящик · " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
                builder.AppendLine("Причина: " + reason);
                builder.AppendLine("Версия: " + App.Version);
                if (error != null)
                {
                    builder.AppendLine("Исключение: " + error.GetType().Name + ": " + error.Message);
                    builder.AppendLine(error.StackTrace ?? "");
                }
                builder.AppendLine();
                builder.AppendLine("=== состояние ===");
                try
                {
                    if (_state != null) builder.AppendLine(_state());
                }
                catch
                {
                }
                builder.AppendLine("=== последние записи ===");
                foreach (var line in Snapshot())
                {
                    builder.AppendLine(line.At.ToString("HH:mm:ss") + " [" + line.Level + "] " + line.Text);
                }
                File.WriteAllText(path, builder.ToString(), new UTF8Encoding(false));
                return path;
            }
            catch
            {
                return "";
            }
        }
    }
}
