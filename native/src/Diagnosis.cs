using System;
using System.Collections.Generic;

namespace ZapretNative
{
    /// <summary>Строка диагноза: что показала проверка и как это объяснить.</summary>
    public sealed class DiagnosisRow
    {
        public string Name = "";
        public string Cause = "";
        public string Verdict = "";
        public bool Ok;
        public int Ms;
    }

    /// <summary>
    /// Диагноз DPI: собирает причины отказов проверок в человеческий вывод —
    /// «RST после ClientHello», «таймаут — фильтр по SNI», «UDP-блок» — и
    /// подсказывает, какие пресеты имеют смысл.
    /// </summary>
    public sealed class DpiDiagnosis
    {
        public readonly List<DiagnosisRow> Rows = new List<DiagnosisRow>();
        public string Summary = "";
        public string Recommendation = "";
        public DateTime At = DateTime.Now;

        public static DpiDiagnosis Build(List<CheckResult> checks, List<string> presets)
        {
            var diagnosis = new DpiDiagnosis();
            int ok = 0, rsts = 0, timeouts = 0, dns = 0, udp = 0, other = 0;
            foreach (var check in checks)
            {
                var row = new DiagnosisRow { Name = check.Name, Cause = check.Cause ?? "", Ok = check.Ok, Ms = check.Ms };
                if (check.Ok)
                {
                    row.Verdict = "доступно";
                    ok++;
                }
                else
                {
                    var cause = row.Cause;
                    if (Has(cause, "RST"))
                    {
                        row.Verdict = "RST — DPI рвёт соединение";
                        rsts++;
                    }
                    else if (Has(cause, "таймаут") || Has(cause, "timeout"))
                    {
                        row.Verdict = "таймаут — похоже на фильтр по SNI";
                        timeouts++;
                    }
                    else if (Has(cause, "DNS"))
                    {
                        row.Verdict = "DNS-блок";
                        dns++;
                    }
                    else if (Has(cause, "UDP"))
                    {
                        row.Verdict = "UDP-блок (голос)";
                        udp++;
                    }
                    else
                    {
                        row.Verdict = "ошибка: " + (string.IsNullOrEmpty(check.Error) ? cause : check.Error);
                        other++;
                    }
                }
                diagnosis.Rows.Add(row);
            }
            var parts = new List<string>();
            if (rsts > 0) parts.Add("RST: " + rsts);
            if (timeouts > 0) parts.Add("таймаутов: " + timeouts);
            if (udp > 0) parts.Add("UDP: " + udp);
            if (dns > 0) parts.Add("DNS: " + dns);
            if (other > 0) parts.Add("прочих: " + other);
            diagnosis.Summary = ok + " из " + checks.Count + " доступны" +
                (parts.Count == 0 ? " · DPI не мешает" : " · " + string.Join(", ", parts.ToArray()));
            diagnosis.Recommendation = Recommend(rsts, timeouts, dns, udp, presets);
            return diagnosis;
        }

        private static bool Has(string text, string value)
        {
            return !string.IsNullOrEmpty(text) && text.IndexOf(value, StringComparison.OrdinalIgnoreCase) >= 0;
        }

        private static string Recommend(int rsts, int timeouts, int dns, int udp, List<string> presets)
        {
            var hints = new List<string>();
            var wanted = new List<string>();
            if (rsts > 0)
            {
                hints.Add("провайдер рвёт TLS — нужны стратегии split/fake");
                wanted.Add("split");
                wanted.Add("fake");
            }
            if (timeouts > 0)
            {
                hints.Add("таймауты — попробуйте oob/autottl");
                wanted.Add("oob");
                wanted.Add("autottl");
                wanted.Add("ttl");
            }
            if (udp > 0)
            {
                hints.Add("UDP-блок — нужен пресет с фильтром UDP для голоса");
                wanted.Add("udp");
                wanted.Add("discord");
            }
            if (dns > 0) hints.Add("DNS-блок — включите DoH в настройках");
            if (hints.Count == 0) return "Сеть в порядке — менять пресет не нужно.";

            var matches = new List<string>();
            if (presets != null)
            {
                foreach (var preset in presets)
                {
                    foreach (var key in wanted)
                    {
                        if (preset.IndexOf(key, StringComparison.OrdinalIgnoreCase) >= 0 && !matches.Contains(preset))
                        {
                            matches.Add(preset);
                            break;
                        }
                    }
                }
            }
            var text = string.Join("; ", hints.ToArray()) + ".";
            if (matches.Count > 0)
            {
                var take = Math.Min(4, matches.Count);
                text += " Подходящие пресеты: " + string.Join(", ", matches.GetRange(0, take).ToArray()) + ".";
            }
            return text;
        }
    }
}
