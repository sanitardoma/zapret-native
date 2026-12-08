using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace ZapretNative
{
    /// <summary>Итог проверки одного пресета при автоподборе.</summary>
    public sealed class PresetScanResult
    {
        public string Preset = "";
        public int Ok;
        public int Total;
        public int Ping;
        public double Mbps;
        public double Score;
        public int Runs;
        public double Median;
        /// <summary>Стабильность 0..1: насколько совпадают результаты повторных прогонов.</summary>
        public double Stability = 1;
        public string Error = "";
    }

    /// <summary>
    /// Автоподбор пресета: по очереди включает пресеты zapret, проверяет доступность
    /// и меряет скорость, затем выбирает лучший по успешности, скорости и пингу.
    /// </summary>
    public sealed class PresetScanner
    {
        private const int WarmupMs = 3000;
        private const int CheckTimeoutSeconds = 5;
        private const int SpeedBudgetMs = 6000;

        private readonly AppConfig _cfg;
        private readonly ZapretEngine _zapret;
        private readonly Journal _log;
        private readonly object _gate = new object();
        private readonly List<PresetScanResult> _results = new List<PresetScanResult>();
        private CancellationTokenSource _cts;

        public bool Running { get; private set; }
        public bool Cancelled { get; private set; }
        public string Step { get; private set; }
        public int Done { get; private set; }
        public int Total { get; private set; }
        public string Best { get; private set; }
        public string Error { get; private set; }
        public DateTime FinishedAt { get; private set; }

        public PresetScanner(AppConfig cfg, ZapretEngine zapret, Journal log)
        {
            _cfg = cfg;
            _zapret = zapret;
            _log = log;
            Step = "";
            Best = "";
            Error = "";
        }

        public List<PresetScanResult> Snapshot()
        {
            lock (_gate)
            {
                return new List<PresetScanResult>(_results);
            }
        }

        public void Cancel()
        {
            var cts = _cts;
            if (cts != null && !cts.IsCancellationRequested)
            {
                Cancelled = true;
                cts.Cancel();
            }
        }

        /// <summary>
        /// Кандидаты: текущий пресет, general.bat, затем варианты FAKE TLS AUTO / ALT /
        /// SIMPLE / EXP, остальные — в конце. Ограничение — ScanCandidates (0 = все).
        /// </summary>
        public List<string> Candidates()
        {
            var all = _cfg.Presets != null && _cfg.Presets.Count > 0 ? new List<string>(_cfg.Presets) : _zapret.ScanPresets();
            var ordered = new List<string>();
            foreach (var name in new string[] { _cfg.Preset, "general.bat" })
            {
                Add(ordered, all, name);
            }
            foreach (var hint in new string[] { "FAKE TLS AUTO", "ALT", "SIMPLE", "EXP", "general" })
            {
                foreach (var name in all)
                {
                    if (name.IndexOf(hint, StringComparison.OrdinalIgnoreCase) >= 0) Add(ordered, all, name);
                }
            }
            foreach (var name in all) Add(ordered, all, name);
            int limit = _cfg.ScanCandidates <= 0 ? ordered.Count : Math.Min(_cfg.ScanCandidates, ordered.Count);
            return ordered.GetRange(0, limit);
        }

        private static void Add(List<string> ordered, List<string> all, string name)
        {
            if (string.IsNullOrEmpty(name)) return;
            string match = null;
            foreach (var candidate in all)
            {
                if (string.Equals(candidate, name, StringComparison.OrdinalIgnoreCase)) { match = candidate; break; }
            }
            if (match == null) return;
            foreach (var existing in ordered)
            {
                if (string.Equals(existing, match, StringComparison.OrdinalIgnoreCase)) return;
            }
            ordered.Add(match);
        }

        /// <summary>Все цели из конфига плюс критичные узлы Discord/YouTube (до 12).</summary>
        private List<TargetDef> ScanTargets()
        {
            return CheckEngine.WithEssentials(_cfg.Targets);
        }

        /// <summary>Счёт: сначала успешность, потом скорость, потом пинг.</summary>
        public static double Score(PresetScanResult result)
        {
            if (result == null || result.Ok <= 0 || result.Total <= 0) return 0;
            double ratio = (double)result.Ok / result.Total;
            double pingBonus = result.Ping <= 0 ? 0 : Math.Max(0, 1500 - result.Ping);
            return ratio * 100000 + Math.Min(result.Mbps, 300) * 100 + pingBonus;
        }

        private static int Median(List<CheckResult> checks)
        {
            var values = checks.Where(c => c.Ok).Select(c => c.Ms).OrderBy(ms => ms).ToList();
            if (values.Count == 0) return 0;
            return values[values.Count / 2];
        }

        /// <summary>Медиана счёта по прогонам: устойчивее среднего при одном «моргнувшем» прогоне.</summary>
        public static double MedianScore(List<double> scores)
        {
            if (scores == null || scores.Count == 0) return 0;
            var sorted = new List<double>(scores);
            sorted.Sort();
            return sorted[sorted.Count / 2];
        }

        /// <summary>Стабильность: 1 при полном совпадении прогонов, 0 при разбросе больше медианы.</summary>
        public static double StabilityOf(List<double> scores)
        {
            if (scores == null || scores.Count < 2) return 1;
            var median = MedianScore(scores);
            if (median <= 0) return 0;
            double sum = 0;
            foreach (var value in scores) sum += Math.Abs(value - median);
            var deviation = sum / scores.Count;
            var stability = 1.0 - deviation / median;
            if (stability < 0) stability = 0;
            if (stability > 1) stability = 1;
            return stability;
        }

        /// <summary>Полный проход: каждый пресет включается, проверяется и выключается.</summary>
        public Task<List<PresetScanResult>> RunAsync()
        {
            lock (_gate)
            {
                if (Running) return Task.FromResult(new List<PresetScanResult>(_results));
                // Флаг ставим сразу, ещё до запуска задачи: иначе второе нажатие
                // успело бы запустить второй проход.
                Running = true;
                Cancelled = false;
                _results.Clear();
            }
            // Всё, что делает pass (запуск winws, проверки, скорость), уходит в пул
            // потоков: на UI-потоке это замораживало окно на десятки секунд.
            return Task.Run(delegate { return RunCoreAsync(); });
        }

        private async Task<List<PresetScanResult>> RunCoreAsync()
        {
            var candidates = Candidates();
            var originalPreset = _cfg.Preset;
            Done = 0;
            Total = candidates.Count;
            Best = "";
            Error = "";
            FinishedAt = DateTime.MinValue;
            // Бюджет растёт вместе с числом кандидатов: проверка всех пресетов
            // не должна обрываться на середине списка.
            int runsPerPreset = Math.Max(1, Math.Min(3, _cfg.ScanRuns));
            int budgetSeconds = Math.Max(60, _cfg.ScanBudgetSeconds);
            budgetSeconds = Math.Max(budgetSeconds, Math.Min(5400, Total * 20 * runsPerPreset));
            _cts = new CancellationTokenSource(TimeSpan.FromSeconds(budgetSeconds));
            var token = _cts.Token;
            var targets = ScanTargets();
            CheckEngine.Attempts = _cfg.CheckAttempts;
            _log.Info(string.Format(
                "Подбор пресета: {0} кандидатов, {1} целей, прогонов {2}, бюджет {3} с",
                Total, targets.Count, runsPerPreset, budgetSeconds));
            try
            {
                foreach (var preset in candidates)
                {
                    if (token.IsCancellationRequested) break;
                    Step = "Пресет " + (Done + 1) + " из " + Total + ": " + preset;
                    var result = new PresetScanResult { Preset = preset };
                    int runs = Math.Max(1, Math.Min(3, _cfg.ScanRuns));
                    var scores = new List<double>();
                    List<CheckResult> lastChecks = null;
                    for (int run = 0; run < runs; run++)
                    {
                        if (token.IsCancellationRequested) break;
                        string error;
                        if (_zapret.Start(preset, out error))
                        {
                            try
                            {
                                await Task.Delay(WarmupMs, token).ConfigureAwait(false);
                            }
                            catch (OperationCanceledException)
                            {
                                _zapret.Stop();
                                break;
                            }
                            var checks = await CheckEngine.RunAsync(targets, Math.Max(3, _cfg.CheckTimeoutSeconds), token).ConfigureAwait(false);
                            lastChecks = checks;
                            result.Ok = checks.Count(c => c.Ok);
                            result.Total = checks.Count;
                            result.Ping = Median(checks);
                            // Скорость меряем только в последнем прогоне: она дорогая,
                            // а стабильность определяется в первую очередь доступностью.
                            if (result.Ok > 0 && !token.IsCancellationRequested && (run == runs - 1 || runs == 1))
                            {
                                var speed = await SpeedEngine.MeasureAsync(SpeedEngine.Urls(_cfg.SpeedTestUrl), _cfg.SpeedTestBytes, SpeedBudgetMs).ConfigureAwait(false);
                                result.Mbps = speed.Mbps;
                            }
                            _zapret.Stop();
                        }
                        else
                        {
                            result.Error = error;
                        }
                        scores.Add(Score(result));
                    }
                    result.Runs = scores.Count;
                    result.Median = MedianScore(scores);
                    result.Stability = StabilityOf(scores);
                    // Итоговый счёт: медиана прогонов с надбавкой за стабильность.
                    result.Score = result.Median * (0.75 + 0.25 * result.Stability);
                    lock (_gate) _results.Add(result);
                    Done++;
                    _log.Info(string.Format(
                        "Пресет {0}: {1} из {2}, пинг {3} мс, {4:0.0} Мбит/с, прогонов {5}, стабильность {6:0}%, счёт {7:0}",
                        preset, result.Ok, result.Total, result.Ping, result.Mbps, result.Runs, result.Stability * 100, result.Score));
                    if (lastChecks != null && result.Ok < result.Total)
                    {
                        var failed = new List<string>();
                        foreach (var check in lastChecks)
                        {
                            if (!check.Ok) failed.Add(check.Name + " (" + (string.IsNullOrEmpty(check.Cause) ? "сеть" : check.Cause) + ")");
                        }
                        if (failed.Count > 0) _log.Info("  провалы: " + string.Join(", ", failed.ToArray()));
                    }
                }
            }
            catch (Exception ex)
            {
                Error = ex.Message;
                _log.Error("Подбор пресета прерван: " + ex.Message);
            }
            finally
            {
                _zapret.Stop();
                // Скан — это проверка кандидатов: выбранный пресет он не меняет.
                _cfg.Preset = originalPreset;
                var best = Snapshot().Where(r => r.Ok > 0).OrderByDescending(r => r.Score).FirstOrDefault();
                if (best != null)
                {
                    Best = best.Preset;
                    _log.Info(string.Format("Лучший пресет: {0} (пинг {1} мс, {2:0.0} Мбит/с)", best.Preset, best.Ping, best.Mbps));
                }
                else if (string.IsNullOrEmpty(Error))
                {
                    Error = "ни один пресет не дал доступа";
                    _log.Warn("Подбор пресета: " + Error);
                }
                FinishedAt = DateTime.Now;
                Step = "";
                lock (_gate) Running = false;
                var cts = _cts;
                _cts = null;
                if (cts != null) cts.Dispose();
            }
            return Snapshot();
        }
    }
}
