using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace ZapretNative
{
    /// <summary>
    /// Пресет «только браузер»: копия обычного пресета, но WinDivert берёт только
    /// TCP 80/443 и UDP 443. Остальной трафик (игры, античит) идёт напрямую.
    /// </summary>
    public static class BrowserPreset
    {
        public const string Name = "browser-only.bat";

        public static bool Build(string zapretDir, string basePreset, bool voice, out string error)
        {
            error = "";
            try
            {
                if (string.IsNullOrEmpty(zapretDir) || !Directory.Exists(zapretDir))
                {
                    error = "папка zapret не найдена";
                    return false;
                }
                if (string.IsNullOrEmpty(basePreset))
                {
                    error = "не выбран базовый пресет";
                    return false;
                }
                var source = Path.Combine(zapretDir, basePreset);
                if (!File.Exists(source))
                {
                    error = "пресет не найден: " + basePreset;
                    return false;
                }
                var lines = File.ReadAllLines(source);
                bool patched = false;
                for (int i = 0; i < lines.Length; i++)
                {
                    if (lines[i].IndexOf("winws2.exe", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    var line = lines[i];
                    // Убираем прежние фильтры пресета и ставим свои: TCP 80,443 и UDP 443.
                    line = Regex.Replace(line, @"--wf-tcp-out=\S+", "--wf-tcp-out=80,443");
                    line = Regex.Replace(line, @"--wf-udp-out=\S+", voice ? "--wf-udp-out=443,19294-19344,50000-50100" : "--wf-udp-out=443");
                    if (line.IndexOf("--wf-tcp-out=", StringComparison.Ordinal) < 0)
                    {
                        line = line.Replace("winws2.exe\"", "winws2.exe\" --wf-tcp-out=80,443");
                    }
                    if (line.IndexOf("--wf-udp-out=", StringComparison.Ordinal) < 0)
                    {
                        line = line.Replace("winws2.exe\"", "winws2.exe\" " + (voice ? "--wf-udp-out=443,19294-19344,50000-50100" : "--wf-udp-out=443"));
                    }
                    lines[i] = line;
                    patched = true;
                }
                if (!patched)
                {
                    error = "в пресете нет строки winws2.exe";
                    return false;
                }
                File.WriteAllLines(Path.Combine(zapretDir, Name), lines, new UTF8Encoding(false));
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }
    }
}
