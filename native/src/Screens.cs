using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;

namespace ZapretNative
{
    internal static class Kit
    {
        public static Border CardHeader(string title, string hint, UIElement right)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var text = new StackPanel();
            text.Children.Add(new TextBlock { Text = Loc.T(title), FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            if (!string.IsNullOrEmpty(hint))
            {
                text.Children.Add(new TextBlock { Text = Loc.T(hint), FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 3, 0, 0), TextWrapping = TextWrapping.Wrap });
            }
            grid.Children.Add(text);
            if (right != null)
            {
                Grid.SetColumn(right, 1);
                var element = right as FrameworkElement;
                if (element != null) element.VerticalAlignment = VerticalAlignment.Center;
                grid.Children.Add(right);
            }
            return new Border { Child = grid, Margin = new Thickness(0, 0, 0, 14) };
        }

        public static Border StatusLine(string label, string value, Brush color)
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            row.Children.Add(Ui.Dot(color, 7));
            var text = new TextBlock { Text = label, FontSize = 12, Foreground = Theme.P.TextDim, Margin = new Thickness(7, 0, 6, 0), VerticalAlignment = VerticalAlignment.Center };
            row.Children.Add(text);
            row.Children.Add(new TextBlock { Text = value, FontSize = 12, FontWeight = FontWeights.SemiBold, Foreground = color, VerticalAlignment = VerticalAlignment.Center });
            return new Border { Child = row, Margin = new Thickness(0, 3, 0, 3) };
        }

        public static void OpenPath(string path)
        {
            try
            {
                if (string.IsNullOrEmpty(path) || !Directory.Exists(path)) return;
                Process.Start(new ProcessStartInfo("explorer.exe", "\"" + path + "\"") { UseShellExecute = true });
            }
            catch
            {
            }
        }

        public static void Copy(string text)
        {
            try
            {
                if (!string.IsNullOrEmpty(text)) Clipboard.SetText(text);
            }
            catch
            {
            }
        }

        public static string CauseText(string cause, string error)
        {
            if (!string.IsNullOrEmpty(cause)) return cause;
            return string.IsNullOrEmpty(error) ? "сеть" : error;
        }
    }

    /// <summary>Главная: схема подключения, сценарии и проверки.</summary>
    public sealed class DashboardScreen : IScreen
    {
        private readonly App _app;
        private readonly MainWindow _window;
        private TextBlock _bypassState;
        private TextBlock _bypassPreset;
        private Border _bypassChip;
        private TextBlock _bypassChipText;
        private TextBlock _vpnState;
        private TextBlock _vpnPort;
        private Border _vpnChip;
        private TextBlock _vpnChipText;
        private Line _lineBypass;
        private Line _lineVpn;
        private Line _lineBypassOut;
        private Line _lineVpnOut;
        private Line _lineDirect;        private StackPanel _results;
        private TextBlock _resultsHint;
        private ProgressBar _scanBar;
        private TextBlock _scanStep;
        private TextBlock _scanBest;
        private TextBlock _scanButtonText;
        private StackPanel _scanResults;
        private Border _scanCancel;
        private double _scanBarValue = -1;
        private int _scanShownDone = -1;
        private bool _scanShownRunning;
        private bool _checksRunning;
        private List<CheckResult> _lastResults;

        public DashboardScreen(App app, MainWindow window)
        {
            _app = app;
            _window = window;
        }

        public UIElement Build()
        {
            var col = new StackPanel();
            var health = Ui.Card(BuildHealthCard(), 18);
            health.Margin = new Thickness(0, 0, 0, 14);
            col.Children.Add(health);
            var diagram = Ui.Card(BuildDiagram(), 18);
            diagram.Margin = new Thickness(0, 0, 0, 14);
            col.Children.Add(diagram);

            var cards = new Grid();
            cards.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            cards.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(14) });
            cards.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var checks = Ui.Card(BuildChecks(), 18);
            Grid.SetColumn(checks, 0);
            cards.Children.Add(checks);
            var side = new StackPanel();
            var scenarios = Ui.Card(BuildScenarios(), 18);
            scenarios.Margin = new Thickness(0, 0, 0, 14);
            side.Children.Add(scenarios);
            var tips = Ui.Card(BuildTips(), 18);
            side.Children.Add(tips);
            Grid.SetColumn(side, 2);
            cards.Children.Add(side);
            col.Children.Add(cards);

            var scan = Ui.Card(BuildScanCard(), 18);
            scan.Margin = new Thickness(0, 14, 0, 0);
            col.Children.Add(scan);

            var speed = Ui.Card(BuildSpeedCard(), 18);
            speed.Margin = new Thickness(0, 14, 0, 0);
            col.Children.Add(speed);
            return Ui.Scroll(col);
        }

        /// <summary>График последних замеров скорости сторожа.</summary>
        private UIElement BuildSpeedCard()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Скорость", "Последние замеры сторожа скорости", null));
            var samples = _app.Cfg.SpeedHistory;
            if (samples == null || samples.Count < 2)
            {
                stack.Children.Add(Ui.Small("пока нет замеров — включите обход, сторож замерит скорость автоматически"));
                return stack;
            }
            var line = new System.Windows.Shapes.Polyline
            {
                Stroke = Theme.P.Green,
                StrokeThickness = 2,
                StrokeLineJoin = PenLineJoin.Round,
                Stretch = Stretch.Fill,
                Margin = new Thickness(2, 6, 2, 2)
            };
            int max = 1;
            foreach (var sample in samples) if (sample.Mbps > max) max = sample.Mbps;
            int count = samples.Count;
            for (int i = 0; i < count; i++)
            {
                double x = count == 1 ? 0 : (double)i / (count - 1) * 100.0;
                double y = 100.0 - Math.Min(100.0, samples[i].Mbps * 100.0 / max);
                line.Points.Add(new Point(x, y));
            }
            var host = new Grid { Height = 56, ClipToBounds = true, Margin = new Thickness(0, 4, 0, 4) };
            host.Children.Add(line);
            stack.Children.Add(host);
            stack.Children.Add(Ui.Small("максимум " + max + " Мбит/с · последний " + samples[0].Mbps + " Мбит/с (" + samples[0].At.ToString("HH:mm") + ")"));
            return stack;
        }

        private UIElement BuildScanCard()
        {
            var stack = new StackPanel();
            _scanCancel = Ui.Ghost("Остановить", delegate { _app.CancelScan(); });
            var scanButton = Ui.ButtonP("Подобрать и включить", true, delegate
            {
                _app.StartScanAndEnable();
                _window.RefreshAll();
            });
            _scanButtonText = scanButton.Child as TextBlock;
            var buttons = Ui.Row(10, scanButton, _scanCancel);
            stack.Children.Add(Kit.CardHeader("Подбор пресета", "По очереди включает пресеты, проверяет доступность, меряет пинг и скорость и оставляет лучший", buttons));
            stack.Children.Add(Ui.RowItem("Подбирать при включении обхода", "Сначала подбор, потом включение лучшего пресета", Ui.Switch(_app.Cfg.AutoScan, delegate (bool value)
            {
                _app.Cfg.AutoScan = value;
                _app.Save();
                _app.Log.Info(value ? "Автоподбор пресета включён" : "Автоподбор пресета выключен");
            })));
            _scanStep = Ui.Small("Ещё не запускался");
            _scanStep.Margin = new Thickness(0, 10, 0, 0);
            stack.Children.Add(_scanStep);
            _scanBar = new ProgressBar
            {
                Height = 6,
                Minimum = 0,
                Maximum = 100,
                Value = 0,
                Foreground = Theme.P.Green,
                Background = Theme.P.Raised,
                BorderThickness = new Thickness(0),
                Margin = new Thickness(0, 6, 0, 8)
            };
            stack.Children.Add(_scanBar);
            _scanBest = Ui.Body("");
            stack.Children.Add(_scanBest);
            _scanResults = new StackPanel();
            stack.Children.Add(_scanResults);
            return stack;
        }

        private void SetScanBar(double value)
        {
            if (_scanBar == null) return;
            if (Math.Abs(_scanBarValue - value) < 0.5) return;
            _scanBarValue = value;
            _scanBar.Value = value;
        }

        private void RenderScanResults()
        {
            if (_scanResults == null) return;
            _scanResults.Children.Clear();
            var rows = _app.Scanner.Snapshot();
            if (rows.Count == 0) return;
            string best = _app.Scanner.Best;
            foreach (var row in rows)
            {
                var grid = new Grid();
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(92) });
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(86) });
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(96) });
                bool isBest = !string.IsNullOrEmpty(best) && string.Equals(best, row.Preset, StringComparison.OrdinalIgnoreCase);
                var name = new StackPanel();
                var nameRow = new StackPanel { Orientation = Orientation.Horizontal };
                nameRow.Children.Add(new TextBlock
                {
                    Text = row.Preset,
                    FontSize = 12,
                    FontWeight = isBest ? FontWeights.SemiBold : FontWeights.Normal,
                    Foreground = isBest ? Theme.P.Green : Theme.P.TextDim,
                    TextTrimming = TextTrimming.CharacterEllipsis
                });
                if (isBest)
                {
                    var badge = Ui.Badge("лучший", Theme.P.Green, Theme.P.GreenBg);
                    badge.Margin = new Thickness(8, 0, 0, 0);
                    nameRow.Children.Add(badge);
                }
                name.Children.Add(nameRow);
                if (!string.IsNullOrEmpty(row.Error))
                {
                    name.Children.Add(new TextBlock { Text = row.Error, FontSize = 10, Foreground = Theme.P.Red, TextWrapping = TextWrapping.Wrap });
                }
                grid.Children.Add(name);
                var ok = new TextBlock
                {
                    Text = row.Total > 0 ? row.Ok + " из " + row.Total : "—",
                    FontSize = 11.5,
                    Foreground = row.Ok > 0 ? Theme.P.TextDim : Theme.P.TextMute
                };
                Grid.SetColumn(ok, 1);
                grid.Children.Add(ok);
                var ping = new TextBlock
                {
                    Text = row.Ok > 0
                        ? row.Ping + " мс" + (row.Runs > 1 ? " · стаб. " + (int)Math.Round(row.Stability * 100) + "%" : "")
                        : "—",
                    FontSize = 11.5,
                    Foreground = Theme.P.TextMute
                };
                Grid.SetColumn(ping, 2);
                grid.Children.Add(ping);
                var speed = new TextBlock
                {
                    Text = row.Mbps > 0 ? row.Mbps.ToString("0.0") + " Мбит/с" : (row.Ok > 0 ? "—" : ""),
                    FontSize = 11.5,
                    Foreground = Theme.P.TextMute
                };
                Grid.SetColumn(speed, 3);
                grid.Children.Add(speed);
                _scanResults.Children.Add(new Border { Child = grid, Padding = new Thickness(0, 4, 0, 4) });
            }
        }

        /// <summary>Здоровье соединения: одна цифра из уже собранных данных.</summary>
        private UIElement BuildHealthCard()
        {
            int total = CheckEngine.WithEssentials(_app.Cfg.Targets).Count;
            int ok = (int)Math.Round((double)_app.Cfg.LastOkCount);
            if (ok > total) ok = total;
            if (ok < 0) ok = 0;
            double speed = _app.Cfg.SpeedHistory != null && _app.Cfg.SpeedHistory.Count > 0 ? _app.Cfg.SpeedHistory[0].Mbps : 0;
            int ping = _app.Cfg.ScanHistory != null && _app.Cfg.ScanHistory.Count > 0 ? _app.Cfg.ScanHistory[0].Ping : 0;
            double stability = _app.Cfg.LastStability > 0
                ? _app.Cfg.LastStability
                : (_app.Cfg.ScanHistory != null && _app.Cfg.ScanHistory.Count > 0 ? _app.Cfg.ScanHistory[0].Stability : 0);
            bool hasData = ok > 0 || speed > 0;
            int score = HealthScore.Compute(ok, total, speed, ping, stability);
            var stack = new StackPanel();
            var header = Kit.CardHeader("Здоровье соединения", "Одна цифра: доступность, скорость, пинг и стабильность", null);
            stack.Children.Add(header);
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            row.Children.Add(new TextBlock
            {
                Text = hasData ? score.ToString() : "—",
                FontSize = 34,
                FontWeight = FontWeights.SemiBold,
                Foreground = !hasData ? Theme.P.TextMute : (score >= 60 ? Theme.P.Green : (score >= 40 ? Theme.P.Amber : Theme.P.Red))
            });
            var text = new StackPanel { Margin = new Thickness(14, 2, 0, 0) };
            text.Children.Add(new TextBlock { Text = hasData ? HealthScore.Label(score) : "нет данных", FontSize = 14, Foreground = Theme.P.Text });
            text.Children.Add(new TextBlock
            {
                Text = hasData
                    ? HealthScore.Breakdown(ok, total, speed, ping, stability)
                    : "Запустите проверку на Главной — оценка появится сразу",
                FontSize = 11.5,
                Foreground = Theme.P.TextMute
            });
            row.Children.Add(text);
            stack.Children.Add(row);
            if (hasData)
            {
                var details = new StackPanel { Margin = new Thickness(0, 10, 0, 0) };
                details.Children.Add(DetailRow(ok >= total ? Theme.P.Green : Theme.P.Amber, "Цели",
                    ok + " из " + total));
                details.Children.Add(DetailRow(speed > 0 ? Theme.P.Green : Theme.P.TextMute, "Скорость",
                    speed > 0 ? speed.ToString("0.0") + " Мбит/с" : "не замерялась"));
                details.Children.Add(DetailRow(ping > 0 ? (ping < 120 ? Theme.P.Green : Theme.P.Amber) : Theme.P.TextMute,
                    "Пинг", ping > 0 ? ping + " мс" : "нет данных"));
                details.Children.Add(DetailRow(stability >= 0.8 ? Theme.P.Green : Theme.P.Amber, "Стабильность",
                    (stability * 100).ToString("0") + "%"));
                details.Children.Add(DetailRow(Theme.P.TextMute, "По дням", HealthHistory.Summary(_app)));
                stack.Children.Add(details);
            }
            stack.Children.Add(Ui.Small("Считается по последним проверкам, замеру скорости и стабильности пресета — без обращения к сети."));
            return stack;
        }

        private static UIElement DetailRow(Brush color, string title, string value)
        {
            var grid = new Grid { Margin = new Thickness(0, 2, 0, 2) };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var dot = Ui.Dot(color, 8);
            dot.Margin = new Thickness(0, 0, 8, 0);
            dot.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(dot, 0);
            grid.Children.Add(dot);
            var label = new TextBlock { Text = title, FontSize = 11.5, Foreground = Theme.P.TextDim, VerticalAlignment = VerticalAlignment.Center };
            Grid.SetColumn(label, 1);
            grid.Children.Add(label);
            var number = new TextBlock { Text = value, FontSize = 11.5, Foreground = Theme.P.Text, VerticalAlignment = VerticalAlignment.Center };
            Grid.SetColumn(number, 2);
            grid.Children.Add(number);
            return grid;
        }

        private UIElement BuildDiagram()
        {
            var stack = new StackPanel();
            var header = new Grid();
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var titles = new StackPanel();
            titles.Children.Add(new TextBlock { Text = Loc.T("Схема подключения"), FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            titles.Children.Add(new TextBlock { Text = Loc.T("Видно, какой трафик куда идёт"), FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 2, 0, 0) });
            header.Children.Add(titles);
            stack.Children.Add(header);
            stack.Children.Add(new Border { Height = 10 });

            var canvas = new Canvas { Width = 700, Height = 316, HorizontalAlignment = HorizontalAlignment.Left };

            // Линии рисуются первыми: узлы и подписи должны быть поверх них.
            _lineDirect = Line(Theme.P.BorderStrong, 1.4, true);
            SetLine(_lineDirect, 78, 150, 520, 150);
            canvas.Children.Add(_lineDirect);
            var directText = new TextBlock { Text = "прямой путь", FontSize = 10.5, Foreground = Theme.P.TextMute };
            Place(canvas, directText, 300, 132);
            _lineBypass = Line(Theme.P.TextMute, 1.6, false);
            SetLine(_lineBypass, 78, 145, 240, 68);
            canvas.Children.Add(_lineBypass);
            _lineVpn = Line(Theme.P.TextMute, 1.6, false);
            SetLine(_lineVpn, 78, 160, 240, 242);
            canvas.Children.Add(_lineVpn);
            _lineBypassOut = Line(Theme.P.TextMute, 1.6, false);
            SetLine(_lineBypassOut, 460, 68, 520, 130);
            canvas.Children.Add(_lineBypassOut);
            _lineVpnOut = Line(Theme.P.TextMute, 1.6, false);
            SetLine(_lineVpnOut, 460, 242, 520, 196);
            canvas.Children.Add(_lineVpnOut);

            var internet = new Border
            {
                Width = 62,
                Height = 62,
                CornerRadius = new CornerRadius(31),
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.BorderStrong,
                BorderThickness = new Thickness(1),
                Child = Ui.Icon("M12 2 A10 10 0 1 0 12.01 2 M2 12 H22 M12 2 C16 6 16 18 12 22 M12 2 C8 6 8 18 12 22", 26, Theme.P.TextDim)
            };
            var internetLabel = new TextBlock { Text = "Интернет", FontSize = 12, Foreground = Theme.P.TextDim, Width = 100, TextAlignment = TextAlignment.Center };
            Place(canvas, internet, 14, 118);
            Place(canvas, internetLabel, -4, 186);

            var bypass = new Border
            {
                Width = 220,
                Height = 92,
                CornerRadius = new CornerRadius(12),
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.BorderStrong,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(14, 10, 14, 10)
            };
            var bypassStack = new StackPanel();
            bypassStack.Children.Add(new TextBlock { Text = "Обход DPI", FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            _bypassState = new TextBlock { Text = "выключен", FontSize = 12, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 3, 0, 0) };
            _bypassPreset = new TextBlock { Text = "", FontSize = 10.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 2, 0, 0), TextTrimming = TextTrimming.CharacterEllipsis };
            bypassStack.Children.Add(_bypassState);
            bypassStack.Children.Add(_bypassPreset);
            bypass.Child = bypassStack;
            Place(canvas, bypass, 240, 22);

            _bypassChip = Ui.Chip("Включить обход", false, delegate
            {
                _app.ToggleBypass();
                _window.RefreshAll();
            });
            _bypassChipText = _bypassChip.Child as TextBlock;
            Place(canvas, _bypassChip, 240, 120);

            var vpn = new Border
            {
                Width = 220,
                Height = 92,
                CornerRadius = new CornerRadius(12),
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.BorderStrong,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(14, 10, 14, 10)
            };
            var vpnStack = new StackPanel();
            vpnStack.Children.Add(new TextBlock { Text = "VPN", FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            _vpnState = new TextBlock { Text = "отключён", FontSize = 12, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 3, 0, 0) };
            _vpnPort = new TextBlock { Text = "SOCKS5 127.0.0.1:" + _app.Incy.Port, FontSize = 10.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 2, 0, 0) };
            vpnStack.Children.Add(_vpnState);
            vpnStack.Children.Add(_vpnPort);
            vpn.Child = vpnStack;
            Place(canvas, vpn, 240, 196);

            _vpnChip = Ui.Chip("Подключить VPN", false, delegate
            {
                _app.ToggleVpn();
                _window.RefreshAll();
            });
            _vpnChipText = _vpnChip.Child as TextBlock;
            Place(canvas, _vpnChip, 240, 294);

            var services = new Border
            {
                Width = 190,
                Height = 168,
                CornerRadius = new CornerRadius(12),
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.BorderStrong,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(14, 12, 14, 12)
            };
            var serviceStack = new StackPanel();
            serviceStack.Children.Add(new TextBlock { Text = "Трафик", FontSize = 12, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 0, 0, 8) });
            serviceStack.Children.Add(ServiceRow("YouTube"));
            serviceStack.Children.Add(ServiceRow("Discord"));
            serviceStack.Children.Add(ServiceRow("Telegram"));
            serviceStack.Children.Add(ServiceRow("Игры"));
            services.Child = serviceStack;
            Place(canvas, services, 520, 78);

            stack.Children.Add(canvas);
            return stack;
        }

        private static UIElement ServiceRow(string name)
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 4, 0, 4) };
            row.Children.Add(Ui.Dot(Theme.P.TextMute, 6));
            row.Children.Add(new TextBlock { Text = name, FontSize = 12, Foreground = Theme.P.TextDim, Margin = new Thickness(7, 0, 0, 0) });
            return row;
        }

        private static void Place(Canvas canvas, UIElement element, double left, double top)
        {
            Canvas.SetLeft(element, left);
            Canvas.SetTop(element, top);
            canvas.Children.Add(element);
        }

        private static Line Line(Brush stroke, double thickness, bool dashed)
        {
            return new Line
            {
                Stroke = stroke,
                StrokeThickness = thickness,
                StrokeDashArray = dashed ? new DoubleCollection(new double[] { 4, 4 }) : null,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round
            };
        }

        private static void SetLine(Line line, double x1, double y1, double x2, double y2)
        {
            line.X1 = x1;
            line.Y1 = y1;
            line.X2 = x2;
            line.Y2 = y2;
        }

        private UIElement BuildChecks()
        {
            var stack = new StackPanel();
            var button = Ui.ButtonP("Проверить всё", true, delegate { RunChecks(); });
            var discordOnly = Ui.Ghost("Только Discord", delegate { RunChecks(true); });
            discordOnly.Margin = new Thickness(8, 0, 0, 0);
            var buttons = Ui.Row(0, discordOnly, button);
            stack.Children.Add(Kit.CardHeader("Проверки", "YouTube, Discord, Google, голос по UDP и задержка по каждой цели", buttons));
            _resultsHint = new TextBlock { Text = "Проверка ещё не запускалась", FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 0, 0, 8) };
            stack.Children.Add(_resultsHint);
            _results = new StackPanel();
            stack.Children.Add(_results);
            return stack;
        }

        private UIElement BuildScenarios()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Сценарии", "Быстрые наборы под задачу", null));
            stack.Children.Add(ScenarioRow("auto", "Просто работает", "Пресет general.bat, обход по умолчанию"));
            stack.Children.Add(ScenarioRow("games", "Игры", "Античит требует TUN — здесь только обход UDP"));
            stack.Children.Add(ScenarioRow("stream", "Стримы", "Стабильный аплоад, QUIC выключен"));
            stack.Children.Add(ScenarioRow("max", "Максимум", "Самый агрессивный пресет"));
            stack.Children.Add(ScenarioRow("browser", "Браузер", "Приоритет HTTPS: QUIC выключен, браузер идёт по TCP 443"));
            return stack;
        }

        private UIElement ScenarioRow(string key, string title, string hint)
        {
            var active = string.Equals(_app.Cfg.Scenario, key, StringComparison.OrdinalIgnoreCase);
            var text = new StackPanel();
            text.Children.Add(new TextBlock { Text = title, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = active ? Theme.P.Text : Theme.P.TextDim });
            text.Children.Add(new TextBlock { Text = hint, FontSize = 10.5, Foreground = Theme.P.TextMute, TextWrapping = TextWrapping.Wrap });
            var row = new Border
            {
                Child = text,
                Padding = new Thickness(10, 8, 10, 8),
                CornerRadius = new CornerRadius(9),
                Background = active ? Theme.P.Selected : Brushes.Transparent,
                Cursor = Cursors.Hand,
                Margin = new Thickness(0, 1, 0, 1)
            };
            row.MouseEnter += delegate { if (!active) row.Background = Theme.P.Hover; };
            row.MouseLeave += delegate { if (!active) row.Background = Brushes.Transparent; };
            row.MouseLeftButtonUp += delegate
            {
                _app.ApplyScenario(key);
                _window.RefreshAll();
            };
            Ui.MakeKeyboardButton(row, delegate
            {
                _app.ApplyScenario(key);
                _window.RefreshAll();
            });
            return row;
        }

        private UIElement BuildTips()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Подсказка", null, null));
            stack.Children.Add(Ui.Body("Если YouTube не открывается — включите обход DPI. Если не работает Discord-голос — проверьте профиль «Голос Discord» и пресет с UDP."));
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.Body("VPN нужен для игр с античитом и стримов из OBS: античиты не уживаются с WinDivert."));
            return stack;
        }

        private void RunChecks()
        {
            RunChecks(false);
        }

        /// <summary>Проверка всех целей или только Discord (быстрый цикл под текущую проблему).</summary>
        private void RunChecks(bool discordOnly)
        {
            if (_checksRunning) return;
            _checksRunning = true;
            _resultsHint.Text = discordOnly ? "Проверяю Discord…" : "Проверяю…";
            List<TargetDef> targets;
            if (discordOnly)
            {
                targets = new List<TargetDef>();
                foreach (var target in CheckEngine.WithEssentials(_app.Cfg.Targets))
                {
                    if (target.Name != null && target.Name.IndexOf("Discord", StringComparison.OrdinalIgnoreCase) >= 0) targets.Add(target);
                }
            }
            else
            {
                targets = CheckEngine.WithEssentials(_app.Cfg.Targets);
            }
            var dispatcher = System.Windows.Application.Current.Dispatcher;
            CheckEngine.RunAsync(targets).ContinueWith(delegate (Task<List<CheckResult>> task)
            {
                dispatcher.BeginInvoke(new Action(delegate
                {
                    _checksRunning = false;
                    _lastResults = task.Result;
                    RenderResults();
                    int ok = 0;
                    foreach (var item in _lastResults)
                    {
                        if (item.Ok) ok++;
                        string cause = string.IsNullOrEmpty(item.Cause) ? "" : item.Cause;
                        string detail = item.Ok
                            ? (string.IsNullOrEmpty(item.Error) ? "ок" : "ок · " + item.Error)
                            : (string.IsNullOrEmpty(cause) ? "сеть" : cause) + (string.IsNullOrEmpty(item.Error) ? "" : " · " + item.Error);
                        _app.Log.Info("Проверка " + item.Name + ": " + detail);
                    }
                    _app.Log.Info("Проверки: " + ok + " из " + _lastResults.Count + " доступны");
                    // Здоровье соединения считается по последним проверкам — сохраняем их итог.
                    _app.Cfg.LastOkCount = ok;
                    _app.Save();
                    _window.RefreshStatus();
                }));
            });
        }

        private void RenderResults()
        {
            _results.Children.Clear();
            if (_lastResults == null) return;
            int ok = 0;
            foreach (var item in _lastResults) if (item.Ok) ok++;
            _resultsHint.Text = ok + " из " + _lastResults.Count + " доступны";
            foreach (var item in _lastResults)
            {
                var row = new Grid();
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                var dot = Ui.Dot(item.Ok ? Theme.P.Green : Theme.P.Red, 8);
                dot.Margin = new Thickness(0, 0, 8, 0);
                dot.VerticalAlignment = VerticalAlignment.Center;
                Grid.SetColumn(dot, 0);
                row.Children.Add(dot);
                var text = new StackPanel();
                text.Children.Add(new TextBlock { Text = item.Name, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
                string detail;
                if (item.Ok)
                {
                    detail = string.IsNullOrEmpty(item.Error) ? "доступно" : "доступно · " + item.Error;
                }
                else
                {
                    string cause = string.IsNullOrEmpty(item.Cause) ? "сеть" : item.Cause;
                    string error = item.Error ?? "";
                    if (error.Length > 80) error = error.Substring(0, 80) + "…";
                    detail = string.IsNullOrEmpty(error) ? cause : cause + " · " + error;
                }
                text.Children.Add(new TextBlock { Text = detail, FontSize = 10.5, Foreground = item.Ok ? Theme.P.TextMute : Theme.P.Red, TextWrapping = TextWrapping.Wrap });
                Grid.SetColumn(text, 1);
                row.Children.Add(text);
                var ms = new TextBlock { Text = item.Ms + " мс", FontSize = 11, Foreground = Theme.P.TextMute, VerticalAlignment = VerticalAlignment.Center };
                Grid.SetColumn(ms, 2);
                row.Children.Add(ms);
                _results.Children.Add(new Border { Child = row, Padding = new Thickness(0, 5, 0, 5) });
            }
        }

        public void RefreshStatus()
        {
            bool bypass = _app.Zapret.Running;
            bool vpn = _app.Incy.Running;
            if (_bypassState != null)
            {
                Ui.SetText(_bypassState, bypass ? "включён" : "выключен");
                Ui.SetForeground(_bypassState, bypass ? Theme.P.Green : Theme.P.TextMute);
                _bypassState.FontWeight = bypass ? FontWeights.SemiBold : FontWeights.Normal;
            }
            if (_bypassPreset != null)
            {
                Ui.SetText(_bypassPreset, string.IsNullOrEmpty(_app.Cfg.Preset) ? "пресет не выбран" : "Пресет: " + _app.Cfg.Preset);
            }
            if (_bypassChipText != null)
            {
                Ui.SetText(_bypassChipText, bypass ? "Выключить обход" : "Включить обход");
                _bypassChipText.Foreground = bypass ? Theme.P.Green : Theme.P.TextDim;
            }
            if (_bypassChip != null)
            {
                Ui.SetBrush(_bypassChip, bypass ? Theme.P.ChipOn : Theme.P.ChipOff);
                _bypassChip.BorderBrush = bypass ? Theme.P.Green : Theme.P.Border;
            }
            if (_vpnState != null)
            {
                Ui.SetText(_vpnState, vpn ? "подключён" : "отключён");
                Ui.SetForeground(_vpnState, vpn ? Theme.P.Blue : Theme.P.TextMute);
                _vpnState.FontWeight = vpn ? FontWeights.SemiBold : FontWeights.Normal;
            }
            if (_vpnPort != null)
            {
                Ui.SetText(_vpnPort, "SOCKS5 127.0.0.1:" + _app.Incy.Port);
            }
            if (_vpnChipText != null)
            {
                Ui.SetText(_vpnChipText, vpn ? "Отключить VPN" : "Подключить VPN");
                _vpnChipText.Foreground = vpn ? Theme.P.Blue : Theme.P.TextDim;
            }
            if (_vpnChip != null)
            {
                Ui.SetBrush(_vpnChip, vpn ? Theme.P.BlueBg : Theme.P.ChipOff);
                _vpnChip.BorderBrush = vpn ? Theme.P.Blue : Theme.P.Border;
            }
            if (_lineBypass != null)
            {
                _lineBypass.Stroke = bypass ? Theme.P.Green : Theme.P.TextMute;
                _lineBypassOut.Stroke = bypass ? Theme.P.Green : Theme.P.TextMute;
                _lineVpn.Stroke = vpn ? Theme.P.Blue : Theme.P.TextMute;
                _lineVpnOut.Stroke = vpn ? Theme.P.Blue : Theme.P.TextMute;
            }
            var scanner = _app.Scanner;
            if (_scanStep != null)
            {
                bool running = scanner.Running;
                if (running)
                {
                    Ui.SetText(_scanStep, scanner.Step);
                    SetScanBar(scanner.Total > 0 ? 100.0 * scanner.Done / scanner.Total : 0);
                    Ui.SetText(_scanBest, "Проверено " + scanner.Done + " из " + scanner.Total);
                }
                else
                {
                    SetScanBar(scanner.Total > 0 ? 100.0 * scanner.Done / scanner.Total : 0);
                    if (scanner.FinishedAt != DateTime.MinValue)
                    {
                        Ui.SetText(_scanStep, "Последний подбор: " + scanner.FinishedAt.ToString("HH:mm") + " · пресетов " + scanner.Done);
                    }
                    if (!string.IsNullOrEmpty(scanner.Best))
                    {
                        PresetScanResult bestRow = null;
                        foreach (var row in scanner.Snapshot())
                        {
                            if (string.Equals(row.Preset, scanner.Best, StringComparison.OrdinalIgnoreCase)) bestRow = row;
                        }
                        Ui.SetText(_scanBest, bestRow == null
                            ? "Лучший: " + scanner.Best
                            : string.Format("Лучший: {0} · {1} из {2} · пинг {3} мс · {4:0.0} Мбит/с · стабильность {5:0}%",
                                bestRow.Preset, bestRow.Ok, bestRow.Total, bestRow.Ping, bestRow.Mbps, bestRow.Stability * 100));
                    }
                    else if (!string.IsNullOrEmpty(scanner.Error))
                    {
                        Ui.SetText(_scanBest, scanner.Error);
                    }
                }
                Ui.SetVisible(_scanCancel, running);
                if (_scanShownDone != scanner.Done || _scanShownRunning != running)
                {
                    _scanShownDone = scanner.Done;
                    _scanShownRunning = running;
                    RenderScanResults();
                }
                if (running && _bypassChipText != null) Ui.SetText(_bypassChipText, "Подбираю пресет…");
                if (_scanButtonText != null) Ui.SetText(_scanButtonText, running ? "Подбираю…" : "Подобрать и включить");
            }
        }
    }

    /// <summary>Профили: сервисы, игры и стримы.</summary>
    public sealed class ProfilesScreen : IScreen
    {
        private readonly App _app;
        private readonly MainWindow _window;

        public ProfilesScreen(App app, MainWindow window)
        {
            _app = app;
            _window = window;
        }

        public UIElement Build()
        {
            var col = new StackPanel();
            var header = Ui.Card(new StackPanel
            {
                Children =
                {
                    Ui.H2("Профили сервисов"),
                    new Border { Height = 6 },
                    Ui.Body("Профиль отмечает сервис и подсказывает режим: обход DPI, UDP или VPN. Сами правила обхода задаёт пресет, поэтому переключение профиля не перезапускает zapret.")
                }
            }, 18);
            header.Margin = new Thickness(0, 0, 0, 14);
            col.Children.Add(header);

            var grid = new Grid();
            for (int i = 0; i < 2; i++) grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var left = new StackPanel();
            var right = new StackPanel();
            int index = 0;
            foreach (var profile in Profiles.All)
            {
                var card = ProfileCard(profile);
                card.Margin = new Thickness(0, 0, index % 2 == 0 ? 14 : 0, 10);
                if (index % 2 == 0) left.Children.Add(card);
                else right.Children.Add(card);
                index++;
            }
            Grid.SetColumn(left, 0);
            grid.Children.Add(left);
            Grid.SetColumn(right, 1);
            right.Margin = new Thickness(14, 0, 0, 0);
            grid.Children.Add(right);
            col.Children.Add(grid);
            col.Children.Add(new Border { Height = 6 });
            var footer = Ui.Row(10, Ui.ButtonP("Сохранить профили", true, delegate
            {
                _app.Save();
                _app.Log.Info("Профили сохранены: включено " + CountOn());
                _window.RefreshAll();
            }), Ui.Ghost("Включить рекомендуемые", delegate
            {
                foreach (var profile in Profiles.All) _app.Cfg.Profiles[profile.Id] = profile.EnabledByDefault;
                _app.Save();
                _window.Rebuild();
            }));
            col.Children.Add(footer);
            return Ui.Scroll(col);
        }

        private int CountOn()
        {
            int count = 0;
            foreach (var profile in Profiles.All) if (_app.Cfg.ProfileOn(profile.Id)) count++;
            return count;
        }

        private Border ProfileCard(ProfileDef profile)
        {
            bool on = _app.Cfg.ProfileOn(profile.Id);
            var stack = new StackPanel();
            var top = new Grid();
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var title = new StackPanel();
            var titleRow = new StackPanel { Orientation = Orientation.Horizontal };
            titleRow.Children.Add(new TextBlock { Text = profile.Title, FontSize = 13.5, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text, VerticalAlignment = VerticalAlignment.Center });
            if (!string.IsNullOrEmpty(profile.Badge))
            {
                var badge = Ui.Badge(profile.Badge, profile.NeedsVpn ? Theme.P.Amber : Theme.P.TextDim, profile.NeedsVpn ? Theme.P.AmberBg : Theme.P.Raised);
                badge.Margin = new Thickness(8, 0, 0, 0);
                titleRow.Children.Add(badge);
            }
            title.Children.Add(titleRow);
            title.Children.Add(new TextBlock { Text = profile.Text, FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 4, 0, 0), TextWrapping = TextWrapping.Wrap });
            top.Children.Add(title);
            var toggle = Ui.Switch(on, delegate (bool value)
            {
                _app.Cfg.Profiles[profile.Id] = value;
                _app.Save();
            });
            Grid.SetColumn(toggle, 1);
            toggle.VerticalAlignment = VerticalAlignment.Top;
            top.Children.Add(toggle);
            stack.Children.Add(top);
            return Ui.Card(stack, 14);
        }

        public void RefreshStatus()
        {
        }
    }

    /// <summary>VPN: клиент INCY, порт и мост Telegram.</summary>
    public sealed class VpnScreen : IScreen
    {
        private readonly App _app;
        private readonly MainWindow _window;
        private TextBlock _stateText;
        private TextBlock _portText;
        private Border _connectButton;
        private TextBlock _connectLabel;
        private TextBlock _tgState;
        private TextBlock _tgLink;

        public VpnScreen(App app, MainWindow window)
        {
            _app = app;
            _window = window;
        }

        public UIElement Build()
        {
            var col = new StackPanel();
            var connectCard = Ui.Card(BuildConnect(), 18);
            connectCard.Margin = new Thickness(0, 0, 0, 14);
            col.Children.Add(connectCard);
            var telegram = Ui.Card(BuildTelegram(), 18);
            telegram.Margin = new Thickness(0, 0, 0, 14);
            col.Children.Add(telegram);
            col.Children.Add(Ui.Card(BuildHelp(), 18));
            return Ui.Scroll(col);
        }

        private UIElement BuildConnect()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Локальный клиент INCY", "Серверы выбираются в самом INCY, программа поднимает его и ждёт порт", null));
            _stateText = new TextBlock { Text = "отключён", FontSize = 18, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text };
            stack.Children.Add(_stateText);
            _portText = new TextBlock { Text = "SOCKS5 127.0.0.1:" + _app.Incy.Port, FontSize = 12, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 4, 0, 14) };
            stack.Children.Add(_portText);
            _connectButton = Ui.ButtonP("Подключить VPN", true, delegate
            {
                _app.ToggleVpn();
                _window.RefreshAll();
            });
            _connectLabel = _connectButton.Child as TextBlock;
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            row.Children.Add(_connectButton);
            var open = Ui.Ghost("Открыть INCY", delegate
            {
                try
                {
                    if (File.Exists(_app.Incy.Exe)) Process.Start(new ProcessStartInfo(_app.Incy.Exe) { UseShellExecute = true });
                }
                catch { }
            });
            open.Margin = new Thickness(10, 0, 0, 0);
            row.Children.Add(open);
            var copy = Ui.Ghost("Копировать адрес прокси", delegate { Kit.Copy("socks5://127.0.0.1:" + _app.Incy.Port); });
            copy.Margin = new Thickness(10, 0, 0, 0);
            row.Children.Add(copy);
            stack.Children.Add(row);
            return stack;
        }

        private UIElement BuildTelegram()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Telegram", "Локальный MTProto-прокси tg-ws-proxy", null));
            _tgState = new TextBlock { Text = "мост не настроен", FontSize = 13, Foreground = Theme.P.TextDim, TextWrapping = TextWrapping.Wrap };
            stack.Children.Add(_tgState);
            _tgLink = new TextBlock { Text = string.IsNullOrEmpty(_app.Tg.Link) ? "ссылка tg:// появится после запуска" : _app.Tg.Link, FontSize = 11, Foreground = Theme.P.TextMute, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0) };
            stack.Children.Add(_tgLink);
            stack.Children.Add(new Border { Height = 12 });
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            if (!_app.Tg.Configured)
            {
                row.Children.Add(Ui.ButtonP("Скачать tg-ws-proxy", true, delegate
                {
                    _app.Log.Info("Скачиваю tg-ws-proxy с GitHub…");
                    Task.Factory.StartNew(delegate
                    {
                        string error;
                        if (_app.Tg.Download(out error))
                        {
                            _app.Save();
                            _app.Log.Info("tg-ws-proxy готов к запуску");
                        }
                        else
                        {
                            _app.Log.Error("Скачивание tg-ws-proxy: " + error);
                        }
                        _window.Dispatcher.BeginInvoke(new Action(delegate { _window.Rebuild(); }));
                    });
                }));
            }
            else
            {
                var toggle = Ui.ButtonP(_app.Tg.Running ? "Остановить мост" : "Включить мост", !_app.Tg.Running, delegate
                {
                    if (_app.Tg.Running)
                    {
                        _app.Tg.Stop();
                        _app.Save();
                        _window.RefreshAll();
                        return;
                    }
                    _app.Log.Info("Запускаю tg-ws-proxy…");
                    Task.Factory.StartNew(delegate
                    {
                        _app.Tg.Toggle();
                        _app.Save();
                        _window.Dispatcher.BeginInvoke(new Action(delegate { _window.RefreshAll(); }));
                    });
                });
                row.Children.Add(toggle);
                var open = Ui.Ghost("Открыть в Telegram", delegate { _app.Tg.OpenInTelegram(); });
                open.Margin = new Thickness(10, 0, 0, 0);
                row.Children.Add(open);
                var copy = Ui.Ghost("Копировать ссылку", delegate
                {
                    if (!string.IsNullOrEmpty(_app.Tg.Link)) Kit.Copy(_app.Tg.Link);
                });
                copy.Margin = new Thickness(10, 0, 0, 0);
                row.Children.Add(copy);
            }
            stack.Children.Add(row);
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.Small("Путь, порт и аргументы — в Настройках → Расширенные. tg-ws-proxy работает в трее, а ссылку tg:// " +
                "программа читает из его конфига (%APPDATA%\\TgWsProxy\\config.json) и запоминает. Если ссылка не появилась, вставьте её вручную в настройках."));
            return stack;
        }


        private UIElement BuildHelp()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Как это работает", null, null));
            stack.Children.Add(Ui.Body("1. Обход DPI (zapret) убирает блокировки YouTube и Discord без VPN."));
            stack.Children.Add(new Border { Height = 6 });
            stack.Children.Add(Ui.Body("2. VPN (INCY) поднимает локальный SOCKS5 — он нужен играм с античитом и стримам."));
            stack.Children.Add(new Border { Height = 6 });
            stack.Children.Add(Ui.Body("3. Telegram идёт через SOCKS5 или отдельный мост; ссылку tg:// строит сам мост."));
            return stack;
        }

        public void RefreshStatus()
        {
            bool vpn = _app.Incy.Running;
            if (_stateText != null)
            {
                _stateText.Text = vpn ? "подключён" : "отключён";
                _stateText.Foreground = vpn ? Theme.P.Blue : Theme.P.Text;
            }
            if (_connectLabel != null) _connectLabel.Text = vpn ? "Отключить VPN" : "Подключить VPN";
            if (_connectButton != null) _connectButton.Background = vpn ? Theme.P.Raised : Theme.P.Green;
            if (_tgState != null)
            {
                if (!_app.Tg.Configured) _tgState.Text = "мост tg-ws-proxy не настроен — нажмите «Скачать tg-ws-proxy»";
                else _tgState.Text = _app.Tg.Running
                    ? "мост запущен, порт 127.0.0.1:" + _app.Tg.Port
                    : "мост остановлен";
            }
            if (_tgLink != null)
            {
                _tgLink.Text = string.IsNullOrEmpty(_app.Tg.Link)
                    ? "ссылка tg:// появится после запуска"
                    : _app.Tg.Link;
            }
        }
    }

    /// <summary>Диагностика: список проверок и действий.</summary>
    public sealed class DiagnosticsScreen : IScreen
    {
        private readonly App _app;
        private readonly MainWindow _window;

        public DiagnosticsScreen(App app, MainWindow window)
        {
            _app = app;
            _window = window;
        }

        public UIElement Build()
        {
            var col = new StackPanel();
            var header = new StackPanel { Orientation = Orientation.Horizontal };
            col.Children.Add(header);
            var card = Ui.Card(BuildRows(), 18);
            col.Children.Add(card);
            var actions = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 14, 0, 0), HorizontalAlignment = HorizontalAlignment.Left };
            actions.Children.Add(Ui.ButtonP("Перепроверить", true, delegate { _window.Rebuild(); }));
            var restartDiscord = Ui.Ghost("Перезапустить Discord", delegate { _app.RestartDiscord(); });
            restartDiscord.Margin = new Thickness(10, 0, 0, 0);
            actions.Children.Add(restartDiscord);
            var discord = Ui.Ghost("Проверить Discord через VPN", delegate { _app.CheckDiscordRoute(); });
            discord.Margin = new Thickness(10, 0, 0, 0);
            actions.Children.Add(discord);
            var stopOrphan = Ui.Ghost("Остановить обход", delegate
            {
                _app.Zapret.Stop();
                _app.Save();
                _window.Rebuild();
            });
            stopOrphan.Margin = new Thickness(10, 0, 0, 0);
            actions.Children.Add(stopOrphan);
            var openLog = Ui.Ghost("Папка данных", delegate { Kit.OpenPath(_app.Store.DataDir); });
            openLog.Margin = new Thickness(10, 0, 0, 0);
            actions.Children.Add(openLog);
            col.Children.Add(actions);
            col.Children.Add(Ui.Small("Данные INCY: маршрут Discord идёт через прокси (не direct), системный прокси в Windows выключен, TUN не включён. Поэтому клиент Discord ходит напрямую — включите «Системный прокси на SOCKS INCY» или TUN в INCY. Если и через VPN Discord недоступен, выходной узел не пускает Cloudflare — смените сервер в INCY."));
            var history = BuildHistory();
            if (history != null) col.Children.Add(history);
            return Ui.Scroll(col);
        }

        /// <summary>История подборов: какой пресет выиграл и с каким результатом.</summary>
        private UIElement BuildHistory()
        {
            if (_app.Cfg.ScanHistory == null || _app.Cfg.ScanHistory.Count == 0) return null;
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("История подборов", "Последние автоматические переборы пресетов", null));
            foreach (var entry in _app.Cfg.ScanHistory)
            {
                stack.Children.Add(Row(Theme.P.Green, entry.Preset, entry.Text, null, null));
                stack.Children.Add(Block(1));
            }
            return Ui.Card(stack, 18);
        }

        private UIElement BuildRows()
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader("Состояние", "Проверки выполняются офлайн, без интернета", null));
            bool admin = _app.Elevated;
            stack.Children.Add(Row(admin ? Theme.P.Green : Theme.P.Red, "Права администратора",
                admin ? "есть" : "нет — обход не сможет запустить драйвер",
                admin ? null : "Запустить от имени администратора", delegate { _window.RestartElevated(); }));
            stack.Children.Add(Block(1));

            int errors = _app.Log.Errors;
            int warnings = _app.Log.Warnings;
            stack.Children.Add(Row(errors == 0 ? Theme.P.Green : Theme.P.Amber, "Ошибки за сеанс",
                errors + " ошибок, " + warnings + " предупреждений",
                "Открыть журнал", delegate { _window.Navigate("journal"); }));
            stack.Children.Add(Block(1));

            bool installed = _app.Zapret.Installed;
            stack.Children.Add(Row(installed ? Theme.P.Green : Theme.P.Red, "Zapret",
                installed ? _app.Zapret.Dir : "папка не найдена: " + _app.Zapret.Dir,
                "Выбрать папку", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            bool windivert = _app.Zapret.HasWinDivert;
            stack.Children.Add(Row(windivert ? Theme.P.Green : Theme.P.Amber, "WinDivert.dll",
                windivert ? "на месте" : "файл не найден рядом с winws",
                null, null));
            stack.Children.Add(Block(1));

            int presets = _app.Cfg.Presets.Count;
            stack.Children.Add(Row(presets > 0 ? Theme.P.Green : Theme.P.Amber, "Пресеты",
                presets > 0 ? presets + " шт., активный: " + (_app.Cfg.Preset ?? "не выбран") : "не найдены",
                "Пересканировать", delegate
                {
                    var scanned = _app.Zapret.ScanPresets();
                    _app.Cfg.Presets.Clear();
                    _app.Cfg.Presets.AddRange(scanned);
                    if (scanned.Count > 0 && string.IsNullOrEmpty(_app.Cfg.Preset)) _app.Cfg.Preset = scanned[0];
                    _app.Save();
                    _app.Log.Info("Пресеты пересканированы: " + scanned.Count);
                    _window.Rebuild();
                }));
            stack.Children.Add(Block(1));

            bool incy = _app.Incy.Installed;
            stack.Children.Add(Row(incy ? Theme.P.Green : Theme.P.Amber, "INCY (VPN)",
                incy ? _app.Incy.Exe : "не найден: " + _app.Incy.Exe,
                "Указать путь", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            bool port = _app.Incy.PortOpen();
            stack.Children.Add(Row(port ? Theme.P.Green : Theme.P.TextMute, "Порт VPN",
                "127.0.0.1:" + _app.Incy.Port + (port ? " слушает" : " не слушает"),
                null, null));
            stack.Children.Add(Block(1));

            string driver = _app.Zapret.DriverState();
            bool driverOk = string.Equals(driver, "RUNNING", StringComparison.OrdinalIgnoreCase);
            stack.Children.Add(Row(driverOk ? Theme.P.Green : Theme.P.Amber, "Драйвер WinDivert", driver, null, null));
            stack.Children.Add(Block(1));

            bool killActive = KillSwitch.Active();
            stack.Children.Add(Row(killActive ? Theme.P.Amber : Theme.P.TextMute, "Kill switch",
                killActive
                    ? "активен — трафик заблокирован"
                    : (_app.Cfg.KillSwitch ? "готов (включён в настройках)" : "выключен в настройках"),
                killActive ? "Снять блокировку" : null,
                killActive ? (Action)delegate
                {
                    string info;
                    KillSwitch.Disable(out info);
                    _app.Log.Info("Kill switch: " + info);
                    _window.Rebuild();
                } : null));
            stack.Children.Add(Block(1));

            string dnsVerdict = LeakCheck.DnsVerdict();
            bool dohOn = dnsVerdict.IndexOf("DoH включён", StringComparison.OrdinalIgnoreCase) >= 0;
            stack.Children.Add(Row(dohOn ? Theme.P.Green : Theme.P.Amber, "DNS-утечка", dnsVerdict,
                "Проверить", delegate
                {
                    _app.Log.Info("DNS: " + LeakCheck.DnsVerdict());
                    _window.Rebuild();
                }));
            stack.Children.Add(Block(1));

            bool vpnActive = _app.Incy.Running;
            string ipv6Verdict = LeakCheck.Ipv6Verdict(vpnActive);
            stack.Children.Add(Row(vpnActive && ipv6Verdict.IndexOf("мимо", StringComparison.OrdinalIgnoreCase) >= 0
                ? Theme.P.Amber : Theme.P.TextMute, "IPv6-утечка", ipv6Verdict, null, null));
            stack.Children.Add(Block(1));

            string autostartTarget = ConfigStore.AutostartTarget();
            bool autostartStale = !string.IsNullOrEmpty(autostartTarget)
                && !File.Exists(autostartTarget.Trim('"', ' '));
            if (!string.IsNullOrEmpty(autostartTarget))
            {
                stack.Children.Add(Row(autostartStale ? Theme.P.Amber : Theme.P.TextMute, "Автозапуск",
                    autostartTarget, autostartStale ? "Починить" : null,
                    autostartStale ? (Action)delegate
                    {
                        string repairInfo;
                        ConfigStore.RepairAutostart(Process.GetCurrentProcess().MainModule.FileName, out repairInfo);
                        _app.Log.Info("Автозапуск: " + repairInfo);
                        _window.Rebuild();
                    } : null));
                stack.Children.Add(Block(1));
            }

            string network = NetworkInfo.Name();
            string best = "";
            bool hasBest = network.Length > 0 && _app.Cfg.BestPresets != null
                && _app.Cfg.BestPresets.TryGetValue(network, out best) && !string.IsNullOrEmpty(best);
            if (hasBest)
            {
                stack.Children.Add(Row(Theme.P.Green, "Лучший пресет для сети «" + network + "»", best,
                    "Применить", delegate
                    {
                        _app.StartPresetAsync(best);
                        _app.Log.Info("Сеть «" + network + "»: применяю лучший пресет " + best);
                        _window.Rebuild();
                    }));
                stack.Children.Add(Block(1));
            }

            stack.Children.Add(Row(BrowserProbe.Ok() ? Theme.P.Green : Theme.P.Amber, "Проверка браузера",
                BrowserProbe.Summary(), "Проверить браузер", delegate
                {
                    BrowserProbe.Start(delegate (System.Collections.Generic.List<BrowserProbe.Row> rows)
                    {
                        _app.Log.Info("Браузер: " + BrowserProbe.Summary());
                        _window.Rebuild();
                    });
                }));
            stack.Children.Add(Block(1));

            int foreign = _app.Zapret.ForeignCount();
            stack.Children.Add(Row(foreign > 0 ? Theme.P.Amber : Theme.P.TextMute, "Чужие winws",
                foreign > 0 ? foreign + " шт. вне папки zapret — не трогаем" : "не найдены", null, null));
            stack.Children.Add(Block(1));

            bool bypass = _app.Zapret.Running;
            stack.Children.Add(Row(bypass ? Theme.P.Green : Theme.P.TextMute, "Обход DPI",
                _app.Starting ? "запускается…" : (bypass ? "запущен (PID " + _app.Zapret.Pid + ")" : "остановлен"),
                bypass ? "Остановить" : null, bypass ? (Action)delegate { _app.Zapret.Stop(); _app.Save(); _window.Rebuild(); } : null));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(_app.Cfg.Watchdog ? Theme.P.Green : Theme.P.TextMute, "Сторожевой таймер",
                _app.Cfg.Watchdog ? "включён, не более " + _app.Cfg.WatchdogRestarts + " перезапусков" : "выключен",
                "Настройки", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(_app.Cfg.Quic ? Theme.P.Green : Theme.P.TextMute, "Блокировка QUIC",
                _app.Cfg.Quic ? "включена для браузеров (UDP 443)" : "выключена",
                "Настройки", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(_app.Cfg.SystemProxy ? Theme.P.Green : Theme.P.TextMute, "Системный прокси",
                _app.Cfg.SystemProxy ? "включён: socks=127.0.0.1:" + _app.Incy.Port : "выключен",
                "Настройки", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(_app.SaveFailed ? Theme.P.Amber : Theme.P.Green, "Сохранение настроек",
                _app.SaveFailed ? "последняя запись не удалась" : "в порядке", null, null));
            stack.Children.Add(Block(1));

            if (_app.SafeMode)
            {
                stack.Children.Add(Row(Theme.P.Red, "Безопасный режим",
                    "обход, VPN и прокси не запускаются — запустите без ключа --safe", null, null));
                stack.Children.Add(Block(1));
            }

            bool autostart = ConfigStore.AutostartEnabled();
            stack.Children.Add(Row(autostart ? Theme.P.Green : Theme.P.TextMute, "Автозапуск",
                autostart ? (ConfigStore.AutostartMode() == "task" ? "включён (задача с правами)" : "включён (без прав)") : "выключен",
                "Открыть настройки", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Диагноз DPI",
                _app.LastDiagnosis == null ? "ещё не запускался — покажет, что именно блокирует провайдер" : _app.LastDiagnosis.Summary,
                "Диагностировать", delegate { _app.Diagnose(); }));
            if (_app.LastDiagnosis != null)
            {
                stack.Children.Add(Ui.Small(_app.LastDiagnosis.Recommendation));
                int shown = 0;
                foreach (var row in _app.LastDiagnosis.Rows)
                {
                    if (row.Ok && shown >= 4) continue;
                    stack.Children.Add(Row(row.Ok ? Theme.P.Green : Theme.P.Amber, row.Name,
                        row.Verdict + (row.Ms > 0 ? " · " + row.Ms + " мс" : ""), null, null));
                    shown++;
                }
            }
            stack.Children.Add(Block(1));
            stack.Children.Add(Row(Theme.P.Red, "Плохо работает", "Собрать отчёт: здоровье, диагноз, журнал, конфиг без секретов",
                "Собрать", delegate
                {
                    var report = _app.ExportProblemReport();
                    if (!string.IsNullOrEmpty(report)) Kit.OpenPath(_app.Store.DataDir);
                }));
            stack.Children.Add(Block(1));


            stack.Children.Add(Row(Theme.P.TextMute, "Чёрный ящик", "Журнал и состояние за последние минуты в один файл",
                "Сохранить", delegate { _app.DumpBlackBox(); _window.Rebuild(); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Конфликты", _app.Conflicts(), null, null));
            stack.Children.Add(Block(1));

            string ipset = ZapretLists.IpsetState(_app.Cfg.ZapretDir);
            bool ipsetOk = ipset == "loaded";
            stack.Children.Add(Row(ipsetOk ? Theme.P.Green : Theme.P.Amber, "ipset",
                ipset == "loaded" ? "полный список загружен" : (ipset == "stub" ? "заглушка 203.0.113.113 — IP-правила не работают" : ipset),
                ipsetOk ? null : "Восстановить", ipsetOk ? null : (Action)delegate { _app.RestoreIpset(); _window.Rebuild(); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "MTU", _app.Cfg.Mtu > 0 ? _app.Cfg.Mtu + " байт" : "не определён",
                "Определить", delegate { _app.MeasureMtuNow(); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Отчёт диагностики", "Файл с конфигом (без секретов) и журналом",
                "Сохранить", delegate { _app.ExportDiagnostics(); _window.Rebuild(); }));
            stack.Children.Add(Block(1));
            string zapretLocal = ZapretUpdater.LocalVersion(_app.Cfg.ZapretDir);
            string zapretLatest = _app.Cfg.ZapretLatestVersion;
            bool zapretNew = !string.IsNullOrEmpty(zapretLatest) && !string.IsNullOrEmpty(zapretLocal) && !string.Equals(zapretLocal, zapretLatest, StringComparison.OrdinalIgnoreCase);
            stack.Children.Add(Row(zapretNew ? Theme.P.Amber : Theme.P.Green, "Версия zapret",
                "локально " + (string.IsNullOrEmpty(zapretLocal) ? "неизвестно" : zapretLocal) + (string.IsNullOrEmpty(zapretLatest) ? "" : ", на GitHub " + zapretLatest),
                "Проверить", delegate { _app.CheckZapretVersion(); _window.Rebuild(); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Профиль TLS", TlsSetup.Title(_app.Cfg.TlsMode), "Настройки", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Сеть", NetworkInfo.Name() + " · DoH " + NetworkInfo.DohState(), null, null));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(_app.Lan.Running ? Theme.P.Green : Theme.P.TextMute, "LAN-прокси", _app.Lan.Running ? _app.Lan.Address : "выключен", "Настройки", delegate { _window.Navigate("settings"); }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Командная строка пресета", "winws2 и аргументы текущего пресета",
                "Показать", delegate { _app.Log.Info("Пресет " + _app.Cfg.Preset + ": " + _app.Zapret.DescribeCommand(_app.Cfg.Preset)); }));
            stack.Children.Add(Block(1));

            string winwsOutput = _app.Zapret.LastOutput();
            stack.Children.Add(Row(Theme.P.TextMute, "Вывод winws2", string.IsNullOrEmpty(winwsOutput) ? "пока пусто" : "есть строки (см. журнал)",
                "Показать", delegate
                {
                    var text = _app.Zapret.LastOutput();
                    _app.Log.Info("Вывод winws2: " + (string.IsNullOrEmpty(text) ? "пусто" : text.Replace("\r", "").Replace("\n", " | ")));
                }));
            stack.Children.Add(Block(1));
            stack.Children.Add(Row(Theme.P.TextMute, "TUN (INCY)", IncyInfo.TunnelText(),
                "Открыть INCY", delegate
                {
                    try
                    {
                        if (_app.Incy.Installed) Process.Start(new ProcessStartInfo(_app.Incy.Exe) { UseShellExecute = true, WorkingDirectory = System.IO.Path.GetDirectoryName(_app.Incy.Exe) });
                        else _app.Log.Warn("INCY не найден");
                    }
                    catch (Exception ex)
                    {
                        _app.Log.Warn("Не удалось открыть INCY: " + ex.Message);
                    }
                }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.Amber, "Обновление zapret", "Скачать последний релиз с GitHub и переключиться",
                "Обновить", delegate
                {
                    var confirm = System.Windows.Forms.MessageBox.Show(
                        "Скачать последнюю версию zapret с GitHub, распаковать рядом и переключить программу? Пользовательские списки переносятся.",
                        "Запрет", System.Windows.Forms.MessageBoxButtons.YesNo, System.Windows.Forms.MessageBoxIcon.Question);
                    if (confirm != System.Windows.Forms.DialogResult.Yes) return;
                    _app.UpdateZapret();
                }));
            stack.Children.Add(Block(1));

            stack.Children.Add(Row(Theme.P.TextMute, "Настройки",
                _app.Store.ConfigPath,
                "Открыть файл", delegate { try { Process.Start(new ProcessStartInfo(_app.Store.ConfigPath) { UseShellExecute = true }); } catch { } }));
            return stack;
        }

        private static Border Block(double height)
        {
            return new Border { Height = height };
        }

        private Border Row(Brush color, string title, string detail, string action, Action click)
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var dot = Ui.Dot(color, 9);
            dot.Margin = new Thickness(0, 0, 10, 0);
            dot.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(dot, 0);
            grid.Children.Add(dot);
            var text = new StackPanel();
            text.Children.Add(new TextBlock { Text = title, FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            text.Children.Add(new TextBlock { Text = detail, FontSize = 11.5, Foreground = Theme.P.TextMute, TextWrapping = TextWrapping.Wrap });
            Grid.SetColumn(text, 1);
            grid.Children.Add(text);
            if (!string.IsNullOrEmpty(action))
            {
                var chip = Ui.Chip(action, false, click);
                Grid.SetColumn(chip, 2);
                chip.VerticalAlignment = VerticalAlignment.Center;
                grid.Children.Add(chip);
            }
            return new Border { Child = grid, Padding = new Thickness(0, 6, 0, 6) };
        }

        public void RefreshStatus()
        {
        }
    }

    /// <summary>Журнал: фильтр, поиск и хвост файла.</summary>
    public sealed class JournalScreen : IScreen
    {
        private readonly App _app;
        private readonly MainWindow _window;
        private StackPanel _list;
        private TextBlock _hint;
        private string _filter = "all";
        private string _search = "";
        private int _lastRevision = -1;

        public JournalScreen(App app, MainWindow window)
        {
            _app = app;
            _window = window;
        }

        public UIElement Build()
        {
            var col = new StackPanel();
            var card = Ui.Card(BuildInner(), 18);
            col.Children.Add(card);
            return Ui.Scroll(col);
        }

        private UIElement BuildInner()
        {
            var stack = new StackPanel();
            var toolbar = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 12) };
            toolbar.Children.Add(Ui.Segment(new string[] { "Все", "Ошибки", "Предупреждения" }, 0, delegate (int index)
            {
                _filter = index == 1 ? "error" : (index == 2 ? "warn" : "all");
                Render();
            }));
            var search = Ui.Input("", delegate (string text)
            {
                _search = text ?? "";
                Render();
            }, false, false);
            search.Width = 240;
            search.Margin = new Thickness(12, 0, 0, 0);
            toolbar.Children.Add(search);
            var clear = Ui.Ghost("Очистить", delegate
            {
                _app.Log.Clear();
                Render();
            });
            clear.Margin = new Thickness(12, 0, 0, 0);
            toolbar.Children.Add(clear);
            var open = Ui.Ghost("Открыть файл", delegate
            {
                try { Process.Start(new ProcessStartInfo(_app.Log.FilePath) { UseShellExecute = true }); }
                catch { }
            });
            open.Margin = new Thickness(8, 0, 0, 0);
            toolbar.Children.Add(open);
            stack.Children.Add(toolbar);
            _hint = new TextBlock { Text = "", FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 0, 0, 10) };
            stack.Children.Add(_hint);
            _list = new StackPanel();
            stack.Children.Add(_list);
            Render();
            return stack;
        }

        private void Render()
        {
            if (_list == null) return;
            var lines = _app.Log.Snapshot();
            _list.Children.Clear();
            int shown = 0;
            for (int i = lines.Count - 1; i >= 0 && shown < 200; i--)
            {
                var line = lines[i];
                if (_filter != "all" && !string.Equals(line.Level, _filter, StringComparison.OrdinalIgnoreCase)) continue;
                if (!string.IsNullOrEmpty(_search) && line.Text.IndexOf(_search, StringComparison.OrdinalIgnoreCase) < 0) continue;
                var row = new Grid();
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                var time = new TextBlock { Text = line.TimeText, FontSize = 11.5, Foreground = Theme.P.TextMute, FontFamily = new FontFamily("Consolas"), Margin = new Thickness(0, 0, 10, 0) };
                Grid.SetColumn(time, 0);
                row.Children.Add(time);
                var level = new TextBlock { Text = line.Level.ToUpperInvariant(), FontSize = 10.5, FontWeight = FontWeights.SemiBold, Foreground = LevelColor(line.Level), Width = 52, Margin = new Thickness(0, 0, 10, 0) };
                Grid.SetColumn(level, 1);
                row.Children.Add(level);
                var text = new TextBlock { Text = line.Text, FontSize = 12, Foreground = Theme.P.TextDim, TextWrapping = TextWrapping.Wrap };
                Grid.SetColumn(text, 2);
                row.Children.Add(text);
                _list.Children.Add(new Border { Child = row, Padding = new Thickness(0, 3, 0, 3) });
                shown++;
            }
            _hint.Text = shown == 0 ? "Записей нет" : "Показано " + shown + " из " + lines.Count;
            _lastRevision = _app.Log.Revision;
        }

        private static Brush LevelColor(string level)
        {
            if (string.Equals(level, "error", StringComparison.OrdinalIgnoreCase)) return Theme.P.Red;
            if (string.Equals(level, "warn", StringComparison.OrdinalIgnoreCase)) return Theme.P.Amber;
            return Theme.P.Green;
        }

        public void RefreshStatus()
        {
            if (_app.Log.Revision != _lastRevision) Render();
        }
    }

    /// <summary>Настройки: соединение, обход, интерфейс, автозапуск и расширенные.</summary>
    public sealed class SettingsScreen : IScreen
    {
        private readonly App _app;
        private readonly MainWindow _window;

        public SettingsScreen(App app, MainWindow window)
        {
            _app = app;
            _window = window;
        }

        public UIElement Build()
        {
            var col = new StackPanel();
            col.Children.Add(new TextBlock
            {
                Text = "Поиск по настройкам",
                FontSize = 11.5,
                Foreground = Theme.P.TextMute,
                Margin = new Thickness(2, 0, 0, 6)
            });
            var search = Ui.Input("", delegate (string text) { ApplyFilter(_cards, text); }, false, false);
            search.Margin = new Thickness(0, 0, 0, 12);
            col.Children.Add(search);
            _cards = new StackPanel();
            col.Children.Add(_cards);
            AddSection("Соединение", "Какой путь использовать по умолчанию", ModeRows());
            AddSection("Обход DPI", "Папка zapret и пресет", BypassRows());
            AddSection("Стабильность", "Поведение при сбоях и завершении", StabilityRows());
            AddSection("Сеть и автоматизация", "TLS, QUIC, скорость, расписание, телефон", AutomationRows());
            AddSection("Безопасность и защита", "Откат, античит, пароль прокси, клавиши, домены", SecurityRows());
            AddSection("Интерфейс", "Тема и поведение окна", InterfaceRows());
            AddSection("Автозапуск", "Старт вместе с Windows", AutostartRows());
            AddSection("Программа", "Версия и файлы", ProgramRows());
            AddSection("Расширенные", "VPN, Telegram и данные", AdvancedRows());
            return Ui.Scroll(col);
        }

        private StackPanel _cards;

        /// <summary>Добавить секцию и запомнить её текст для поиска.</summary>
        private void AddSection(string title, string hint, UIElement content)
        {
            var card = Section(title, hint, content);
            var element = card as FrameworkElement;
            if (element != null) element.Tag = TextOf(card);
            _cards.Children.Add(card);
        }

        private static void ApplyFilter(StackPanel host, string query)
        {
            if (host == null) return;
            string text = (query ?? "").Trim();
            foreach (var child in host.Children)
            {
                var element = child as FrameworkElement;
                if (element == null) continue;
                string tag = (element.Tag as string) ?? "";
                element.Visibility = text.Length == 0 || tag.IndexOf(text, StringComparison.OrdinalIgnoreCase) >= 0
                    ? Visibility.Visible : Visibility.Collapsed;
            }
        }

        private static string TextOf(DependencyObject node)
        {
            var builder = new System.Text.StringBuilder();
            CollectText(node, builder);
            return builder.ToString();
        }

        private static void CollectText(DependencyObject node, System.Text.StringBuilder builder)
        {
            if (node == null) return;
            var label = node as TextBlock;
            if (label != null) builder.Append(label.Text).Append(' ');
            var box = node as TextBox;
            if (box != null) builder.Append(box.Text).Append(' ');
            foreach (var child in System.Windows.LogicalTreeHelper.GetChildren(node))
            {
                var element = child as DependencyObject;
                if (element != null) CollectText(element, builder);
            }
        }

        private UIElement Section(string title, string hint, UIElement content)
        {
            var stack = new StackPanel();
            stack.Children.Add(Kit.CardHeader(title, hint, null));
            stack.Children.Add(content);
            var card = Ui.Card(stack, 18);
            card.Margin = new Thickness(0, 0, 0, 14);
            return card;
        }

        private UIElement ModeRows()
        {
            var stack = new StackPanel();
            var index = ModeIndex(_app.Cfg.Mode);
            stack.Children.Add(Ui.Segment(new string[] { "Обход DPI", "VPN", "Обход + VPN", "Прямой путь" }, index, delegate (int selected)
            {
                _app.Cfg.Mode = selected == 0 ? "dpi" : selected == 1 ? "vpn" : selected == 2 ? "hybrid" : "direct";
                _app.Save();
                _app.Log.Info("Режим: " + _app.Cfg.Mode);
                _window.RefreshAll();
            }));
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.Small("Режим — это подсказка для сценариев; фактическое состояние показывают кнопки на Главной."));
            return stack;
        }

        private static int ModeIndex(string mode)
        {
            if (mode == "vpn") return 1;
            if (mode == "hybrid") return 2;
            if (mode == "direct") return 3;
            return 0;
        }

        private UIElement BypassRows()
        {
            var stack = new StackPanel();
            var path = Ui.Input(_app.Cfg.ZapretDir, delegate (string text) { _app.Cfg.ZapretDir = text; _app.Save(); }, false, false);
            stack.Children.Add(Ui.RowItem("Папка zapret", "Где лежат winws2.exe, lua и lists", Ui.Row(8, Ui.Ghost("Выбрать", delegate
            {
                var dialog = new System.Windows.Forms.FolderBrowserDialog();
                dialog.SelectedPath = _app.Cfg.ZapretDir;
                if (dialog.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                {
                    _app.Cfg.ZapretDir = dialog.SelectedPath;
                    _app.Cfg.Presets.Clear();
                    _app.Cfg.Presets.AddRange(_app.Zapret.ScanPresets());
                    _app.Save();
                    _window.Rebuild();
                }
            }), Ui.Ghost("Проверить", delegate
            {
                _app.Log.Info(_app.Zapret.Installed ? "zapret найден: " + _app.Zapret.Dir : "zapret не найден: " + _app.Zapret.Dir);
                _window.Rebuild();
            }))));
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(path);
            var hints = new StackPanel { Margin = new Thickness(0, 8, 0, 0) };
            hints.Children.Add(Ui.Small(_app.Zapret.Installed ? "winws2 найден" : "winws2 не найден — проверьте папку"));
            hints.Children.Add(Ui.Small(_app.Zapret.HasWinDivert ? "WinDivert.dll на месте" : "WinDivert.dll не найден рядом с winws"));
            hints.Children.Add(Ui.Small("Драйвер WinDivert: " + _app.Zapret.DriverState()));
            stack.Children.Add(hints);

            var presets = _app.Cfg.Presets.Count > 0 ? _app.Cfg.Presets.ToArray() : _app.Zapret.ScanPresets().ToArray();
            if (presets.Length == 0)
            {
                stack.Children.Add(new Border { Height = 10 });
                stack.Children.Add(Ui.RowItem("Пресет обхода", "В папке zapret нет .bat-пресетов — проверьте путь выше", null));
                return stack;
            }
            int presetIndex = -1;
            for (int i = 0; i < presets.Length; i++)
            {
                if (string.Equals(presets[i], _app.Cfg.Preset, StringComparison.OrdinalIgnoreCase)) { presetIndex = i; break; }
            }
            if (presetIndex < 0) presetIndex = 0;
            var combo = Ui.Picker(presets, presetIndex, delegate (int selected)
            {
                if (selected >= 0 && selected < presets.Length) _app.Cfg.Preset = presets[selected];
                _app.Save();
            });
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.RowItem("Пресет обхода", "Список .bat из папки zapret", combo));

            stack.Children.Add(new Border { Height = 6 });
            stack.Children.Add(SwitchRow("Блокировать QUIC для браузеров", _app.Cfg.Quic, delegate (bool value)
            {
                _app.SetQuicBlock(value);
                _window.Rebuild();
            }));
            stack.Children.Add(SwitchRow("Discord: обход UDP", _app.Cfg.DiscordUdp, delegate (bool value)
            {
                _app.Cfg.DiscordUdp = value;
                _app.Save();
            }));
            stack.Children.Add(SwitchRow("Сайты .ru/.su/.рф — напрямую", _app.Cfg.RuDirect, delegate (bool value)
            {
                _app.Cfg.RuDirect = value;
                _app.Save();
            }));
            stack.Children.Add(new Border { Height = 12 });
            stack.Children.Add(SwitchRow("Подбирать лучший пресет при включении", _app.Cfg.AutoScan, delegate (bool value)
            {
                _app.Cfg.AutoScan = value;
                _app.Save();
            }));
            var counts = new string[] { "4", "6", "10", "Все" };
            int countIndex = 1;
            if (_app.Cfg.ScanCandidates == 4) countIndex = 0;
            else if (_app.Cfg.ScanCandidates == 10) countIndex = 2;
            else if (_app.Cfg.ScanCandidates <= 0) countIndex = 3;
            stack.Children.Add(Ui.RowItem("Прогонов на пресет", "Больше прогонов — надёжнее выбор, но дольше скан", Ui.Picker(new string[] { "1", "2", "3" }, Math.Max(0, Math.Min(2, _app.Cfg.ScanRuns - 1)), delegate (int selected)
            {
                _app.Cfg.ScanRuns = selected + 1;
                _app.Save();
            })));
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Пресетов на подбор", "Сколько кандидатов проверять перед выбором", Ui.Picker(counts, countIndex, delegate (int selected)
            {
                _app.Cfg.ScanCandidates = selected == 3 ? 0 : (selected == 0 ? 4 : (selected == 1 ? 6 : 10));
                _app.Save();
            })));
            var url = Ui.Input(_app.Cfg.SpeedTestUrl, delegate (string text)
            {
                _app.Cfg.SpeedTestUrl = text;
                _app.Save();
            }, false, false);
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Тест скорости", "Адрес, отдающий поток данных для замера", null));
            stack.Children.Add(url);
            return stack;
        }

        /// <summary>Настройки стабильности: завершение, сторожевой таймер, проверки, прокси.</summary>
        private UIElement StabilityRows()
        {
            var stack = new StackPanel();
            stack.Children.Add(SwitchRow("Останавливать обход и VPN при выходе", _app.Cfg.StopOnExit, delegate (bool value)
            {
                _app.Cfg.StopOnExit = value;
                _app.Save();
            }));
            stack.Children.Add(SwitchRow("Kill switch: блокировать трафик, если обход упал",
                "Аварийная мера: при неудачном запуске обхода внешняя сеть блокируется, LAN остаётся. Правила снимаются при остановке обхода и выходе.",
                _app.Cfg.KillSwitch, delegate (bool value)
            {
                _app.Cfg.KillSwitch = value;
                _app.Save();
                if (!value)
                {
                    string info;
                    KillSwitch.Disable(out info);
                    _app.Log.Info("Kill switch: " + info);
                }
                _window.Rebuild();
            }));
            stack.Children.Add(SwitchRow("Следить за winws2 и перезапускать", _app.Cfg.Watchdog, delegate (bool value)
            {
                _app.Cfg.Watchdog = value;
                _app.Save();
            }));
            var timeouts = new string[] { "4", "6", "8", "12" };
            int timeoutIndex = 0;
            int[] values = new int[] { 4, 6, 8, 12 };
            for (int i = 0; i < values.Length; i++) if (values[i] == _app.Cfg.CheckTimeoutSeconds) timeoutIndex = i;
            stack.Children.Add(Ui.RowItem("Таймаут проверки", "Сколько ждать ответа в одной попытке", Ui.Picker(timeouts, timeoutIndex, delegate (int selected)
            {
                int value = values[Math.Max(0, Math.Min(values.Length - 1, selected))];
                _app.Cfg.CheckTimeoutSeconds = value;
                CheckEngine.TimeoutSeconds = value;
                _app.Save();
            })));
            var attemptNames = new string[] { "1", "2", "3" };
            int attemptIndex = Math.Max(0, Math.Min(2, _app.Cfg.CheckAttempts - 1));
            stack.Children.Add(Ui.RowItem("Повторы проверки", "Одиночный сбой не должен портить оценку", Ui.Picker(attemptNames, attemptIndex, delegate (int selected)
            {
                _app.Cfg.CheckAttempts = Math.Max(1, Math.Min(3, selected + 1));
                CheckEngine.Attempts = _app.Cfg.CheckAttempts;
                _app.Save();
            })));
            stack.Children.Add(SwitchRow("Системный прокси на SOCKS INCY", _app.Cfg.SystemProxy, delegate (bool value)
            {
                _app.SetSystemProxy(value);
                _window.Rebuild();
            }));
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.Small("Прокси пригодится программам, которые не умеют SOCKS. Прежние настройки сохраняются и возвращаются при выключении."));
            return stack;
        }

        /// <summary>TLS, QUIC, сторож скорости, расписание, сети, IPv6 и LAN-прокси.</summary>
        private UIElement AutomationRows()
        {
            var stack = new StackPanel();
            var browserModes = new string[] { "Выключен", "Только выбранные сайты", "Весь браузер" };
            int browserIndex = _app.Cfg.BrowserVpnMode == BrowserProxy.ModeAll ? 2
                : (_app.Cfg.BrowserVpnMode == BrowserProxy.ModeSelected ? 1 : 0);
            stack.Children.Add(Ui.RowItem("Браузерный VPN (PAC)",
                "Выбранные сайты идут через INCY, остальное — напрямую; QUIC лучше выключить",
                Ui.Picker(browserModes, browserIndex, delegate (int selected)
                {
                    _app.Cfg.BrowserVpnMode = selected == 2 ? BrowserProxy.ModeAll
                        : (selected == 1 ? BrowserProxy.ModeSelected : BrowserProxy.ModeOff);
                    string info;
                    if (BrowserProxy.Apply(_app, out info)) _app.Log.Info("Браузерный VPN: " + info);
                    else _app.Log.Warn("Браузерный VPN: " + info);
                    _app.Save();
                    _window.Rebuild();
                })));
            var browserList = Ui.Ghost("Открыть список сайтов", delegate
            {
                BrowserProxy.EnsureList(_app);
                try { Process.Start(new ProcessStartInfo(BrowserProxy.ListPath(_app)) { UseShellExecute = true }); }
                catch (Exception ex) { _app.Log.Warn("Список сайтов: " + ex.Message); }
            });
            browserList.Margin = new Thickness(0, 8, 0, 0);
            browserList.HorizontalAlignment = HorizontalAlignment.Left;
            stack.Children.Add(browserList);
            stack.Children.Add(SwitchRow("Голос Discord в браузерном режиме",
                "Добавляет UDP 19294-19344 и 50000-50100 к браузерному пресету",
                _app.Cfg.BrowserVoice, delegate (bool value)
            {
                _app.Cfg.BrowserVoice = value;
                _app.Save();
                if (string.Equals(_app.Cfg.Scenario, "browser", StringComparison.OrdinalIgnoreCase)
                    && string.Equals(_app.Cfg.Preset, BrowserPreset.Name, StringComparison.OrdinalIgnoreCase))
                {
                    string buildError;
                    if (BrowserPreset.Build(_app.Zapret.Dir, _app.Zapret.PresetForScenario("auto"), value, out buildError))
                        _app.Log.Info("Пресет браузера пересобран: голос Discord " + (value ? "включён" : "выключен"));
                    else
                        _app.Log.Warn("Пресет браузера: " + buildError);
                }
            }));
            var tlsNames = new string[] { "TLS 1.2", "TLS 1.3", "авто (1.2 → 1.3)" };
            int tlsIndex = TlsSetup.Normalize(_app.Cfg.TlsMode) == "13" ? 1 : (TlsSetup.Normalize(_app.Cfg.TlsMode) == "auto" ? 2 : 0);
            stack.Children.Add(Ui.RowItem("Профиль TLS", "1.2 работает там, где DPI режет 1.3 (Discord)", Ui.Picker(tlsNames, tlsIndex, delegate (int selected)
            {
                _app.Cfg.TlsMode = selected == 1 ? "13" : (selected == 2 ? "auto" : "12");
                TlsSetup.Apply(_app.Cfg.TlsMode);
                _app.Save();
                _app.Log.Info("Профиль TLS: " + TlsSetup.Title(_app.Cfg.TlsMode));
            })));
            stack.Children.Add(SwitchRow("QUIC-блок и для Discord", _app.Cfg.QuicDiscord, delegate (bool value)
            {
                _app.Cfg.QuicDiscord = value;
                _app.Save();
                if (_app.Cfg.Quic) _app.SetQuicBlock(true);
            }));
            stack.Children.Add(SwitchRow("Перезапускать Discord после смены пресета", _app.Cfg.RestartDiscordOnSwitch, delegate (bool value)
            {
                _app.Cfg.RestartDiscordOnSwitch = value;
                _app.Save();
            }));
            stack.Children.Add(SwitchRow("Сторож скорости", _app.Cfg.SpeedWatch, delegate (bool value)
            {
                _app.Cfg.SpeedWatch = value;
                _app.Save();
            }));
            var minutes = new string[] { "5", "10", "20", "30" };
            int minutesIndex = 1;
            for (int i = 0; i < minutes.Length; i++) if (minutes[i] == _app.Cfg.SpeedWatchMinutes.ToString()) minutesIndex = i;
            stack.Children.Add(Ui.RowItem("Интервал замера", "Как часто проверять скорость", Ui.Picker(minutes, minutesIndex, delegate (int selected)
            {
                int[] values = new int[] { 5, 10, 20, 30 };
                _app.Cfg.SpeedWatchMinutes = values[Math.Max(0, Math.Min(values.Length - 1, selected))];
                _app.Save();
            })));
            var threshold = Ui.Input(_app.Cfg.SpeedWatchMinMbps.ToString(), delegate (string text)
            {
                int value;
                if (int.TryParse(text, out value) && value > 0 && value < 1000) { _app.Cfg.SpeedWatchMinMbps = value; _app.Save(); }
            }, false, false);
            threshold.Width = 90;
            stack.Children.Add(Ui.RowItem("Порог скорости", "Мбит/с, ниже — искать пресет заново", threshold));
            stack.Children.Add(SwitchRow("Расписание", "Включать и выключать обход по времени", _app.Cfg.ScheduleEnabled, delegate (bool value)
            {
                _app.Cfg.ScheduleEnabled = value;
                _app.Save();
            }));
            var on = Ui.Input(_app.Cfg.ScheduleOn, delegate (string text) { _app.Cfg.ScheduleOn = text; _app.Save(); }, false, false);
            on.Width = 80;
            var off = Ui.Input(_app.Cfg.ScheduleOff, delegate (string text) { _app.Cfg.ScheduleOff = text; _app.Save(); }, false, false);
            off.Width = 80;
            stack.Children.Add(Ui.RowItem("Включить / выключить", "Время ЧЧ:ММ", Ui.Row(8, on, off)));
            stack.Children.Add(SwitchRow("Горячие клавиши", "Ctrl+Alt+Z обход, Ctrl+Alt+V VPN, Ctrl+Alt+D Discord", _app.Cfg.Hotkeys, delegate (bool value)
            {
                _app.Cfg.Hotkeys = value;
                _app.Save();
                if (value) _window.InstallHotkeys();
                else _window.RemoveHotkeys();
            }));
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.Small("Сеть: " + NetworkInfo.Name()));
            stack.Children.Add(SwitchRow("Свой пресет для каждой сети", _app.Cfg.NetProfilesEnabled, delegate (bool value)
            {
                _app.Cfg.NetProfilesEnabled = value;
                _app.Save();
            }));
            stack.Children.Add(Ui.RowItem("Запомнить пресет для этой сети", "При подключении к ней пресет переключится сам", Ui.Ghost("Запомнить", delegate
            {
                _app.RememberNetworkPreset();
                _window.Rebuild();
            })));
            stack.Children.Add(SwitchRow("LAN-прокси для телефона", "HTTP-прокси поверх обхода: " + _app.Lan.Address, _app.Cfg.LanProxyEnabled ? _app.Lan.Running : false, delegate (bool value)
            {
                _app.ToggleLanProxy();
                _window.Rebuild();
            }));
            var lanPort = Ui.Input(_app.Cfg.LanProxyPort.ToString(), delegate (string text)
            {
                int value;
                if (int.TryParse(text, out value) && value > 1024 && value < 65536) { _app.Cfg.LanProxyPort = value; _app.Save(); }
            }, false, false);
            lanPort.Width = 90;
            stack.Children.Add(Ui.RowItem("Порт LAN-прокси", "По умолчанию 10809", lanPort));
            var lanUser = Ui.Input(_app.Cfg.LanProxyUser, delegate (string text) { _app.Cfg.LanProxyUser = text; _app.Save(); }, false, false);
            lanUser.Width = 140;
            var lanPass = Ui.Input(_app.Cfg.LanProxyPassword, delegate (string text) { _app.Cfg.LanProxyPassword = text; _app.Save(); }, true, false);
            lanPass.Width = 140;
            stack.Children.Add(Ui.RowItem("Логин и пароль", "Логин и пароль для телефона", Ui.Row(8, lanUser, lanPass)));
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.Small("IPv6: " + _app.Ipv6State()));
            stack.Children.Add(Ui.RowItem("IPv6", "Иногда провайдер отдаёт IPv6, который ломает обход", Ui.Ghost("Выключить / включить", delegate
            {
                var adapter = NetworkInfo.DefaultAdapter();
                bool currently = NetworkInfo.Ipv6Bound(adapter);
                _app.SetIpv6(!currently);
                _window.Rebuild();
            })));
            stack.Children.Add(Ui.RowItem("Прямой запуск winws2", "Без .bat: видна командная строка и вывод движка", Ui.Switch(_app.Cfg.DirectWinws, delegate (bool value)
            {
                _app.Cfg.DirectWinws = value;
                _app.Save();
                _app.Log.Info(value ? "Включён прямой запуск winws2" : "Запуск через .bat");
            })));
            var extra = Ui.Input(_app.Cfg.ExtraArgs, delegate (string text) { _app.Cfg.ExtraArgs = text; _app.Save(); }, false, false);
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Доп. аргументы winws2", "Добавляются к разобранной команде пресета", null));
            stack.Children.Add(extra);
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(SwitchRow("DNS over HTTPS", "Windows 11: шифрованный DNS (сейчас: " + NetworkInfo.DohState() + ")", NetworkInfo.DohState() == "включён", delegate (bool value)
            {
                _app.SetDoh(value);
                _window.Rebuild();
            }));
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.Small("Отпечаток сети: " + (string.IsNullOrEmpty(NetworkInfo.FingerprintCached()) ? "определяется…" : NetworkInfo.FingerprintCached()) + " · известных сетей: " + _app.Cfg.FingerprintPresets.Count));
            stack.Children.Add(SwitchRow("Пресет по времени суток", "Переключать пресет по часу, если для него запомнен выбор", _app.Cfg.TimeOfDayPresets, delegate (bool value)
            {
                _app.Cfg.TimeOfDayPresets = value;
                _app.Save();
            }));
            stack.Children.Add(Ui.Ghost("Запомнить пресет для этого часа", delegate
            {
                _app.RememberHourPreset(_app.Cfg.Preset);
                _window.Rebuild();
            }));
            foreach (var hour in _app.Cfg.HourPresets)
            {
                var key = hour.Key;
                stack.Children.Add(Ui.RowItem(key + ":00", "пресет: " + hour.Value, Ui.Ghost("Убрать", delegate
                {
                    _app.Cfg.HourPresets.Remove(key);
                    _app.Save();
                    _window.Rebuild();
                })));
            }
            stack.Children.Add(new Border { Height = 8 });

            stack.Children.Add(Ui.Small("Профили сетей: " + (_app.Cfg.NetworkPresets.Count == 0 ? "пока пусто" : "")));
            foreach (var pair in _app.Cfg.NetworkPresets)
            {
                var key = pair.Key;
                stack.Children.Add(Ui.RowItem(key, "пресет: " + pair.Value, Ui.Ghost("Удалить", delegate
                {
                    _app.Cfg.NetworkPresets.Remove(key);
                    _app.Save();
                    _window.Rebuild();
                })));
            }
            return stack;
        }

        /// <summary>Безопасность и защита: откат, античит, LAN-прокси, клавиши, домены, MTU.</summary>
        private UIElement SecurityRows()
        {
            var stack = new StackPanel();
            stack.Children.Add(SwitchRow("Откат при плохом пресете", "Если после смены пресета целей стало заметно меньше — вернуть предыдущий", _app.Cfg.RollbackOnWorse, delegate (bool value)
            {
                _app.Cfg.RollbackOnWorse = value;
                _app.Save();
            }));
            stack.Children.Add(SwitchRow("Пауза на время античита", "WinDivert конфликтует с FACEIT/Vanguard/EAC — обход приостанавливается", _app.Cfg.AntiCheatPause, delegate (bool value)
            {
                _app.Cfg.AntiCheatPause = value;
                _app.Save();
            }));
            var anti = Ui.Input(_app.Cfg.AntiCheatList, delegate (string text) { _app.Cfg.AntiCheatList = text; _app.Save(); }, false, false);
            stack.Children.Add(Ui.RowItem("Процессы античитов", "Через запятую", null));
            stack.Children.Add(anti);
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(SwitchRow("LAN-прокси: доступ из локальной сети", "По умолчанию только этот компьютер; пароль обязателен", _app.Cfg.LanProxyAllowLan, delegate (bool value)
            {
                _app.Cfg.LanProxyAllowLan = value;
                _app.Save();
                if (_app.Lan.Running)
                {
                    _app.ToggleLanProxy();
                    _app.ToggleLanProxy();
                }
            }));
            var password = Ui.Input(_app.Lan.Password, delegate (string text)
            {
                _app.Cfg.LanProxyPasswordEnc = Secrets.Protect(text);
                _app.Cfg.LanProxyPassword = "";
                _app.Save();
            }, true, false);
            password.Width = 160;
            stack.Children.Add(Ui.RowItem("Пароль LAN-прокси", "Хранится зашифрованным (DPAPI)", Ui.Row(8, password, Ui.Ghost("Новый", delegate
            {
                _app.Lan.EnsurePassword();
                _app.Save();
                _app.Log.Info("LAN-прокси: сгенерирован новый пароль");
                _window.Rebuild();
            }))));
            stack.Children.Add(new Border { Height = 10 });
            stack.Children.Add(Ui.Small("Горячие клавиши (Ctrl+Alt+буква)"));
            var keyZ = Ui.Input(_app.Cfg.HotkeyBypass, delegate (string text) { _app.Cfg.HotkeyBypass = NormalizeHotkey(text); _app.Save(); _window.InstallHotkeys(); }, false, false);
            keyZ.Width = 60;
            var keyV = Ui.Input(_app.Cfg.HotkeyVpn, delegate (string text) { _app.Cfg.HotkeyVpn = NormalizeHotkey(text); _app.Save(); _window.InstallHotkeys(); }, false, false);
            keyV.Width = 60;
            var keyD = Ui.Input(_app.Cfg.HotkeyDiscord, delegate (string text) { _app.Cfg.HotkeyDiscord = NormalizeHotkey(text); _app.Save(); _window.InstallHotkeys(); }, false, false);
            keyD.Width = 60;
            stack.Children.Add(Ui.RowItem("Обход / VPN / Discord", "Буквы латиницей", Ui.Row(8, keyZ, keyV, keyD)));
            stack.Children.Add(new Border { Height = 10 });
            var on2 = Ui.Input(_app.Cfg.ScheduleOn2, delegate (string text) { _app.Cfg.ScheduleOn2 = text; _app.Save(); }, false, false);
            on2.Width = 80;
            var off2 = Ui.Input(_app.Cfg.ScheduleOff2, delegate (string text) { _app.Cfg.ScheduleOff2 = text; _app.Save(); }, false, false);
            off2.Width = 80;
            stack.Children.Add(Ui.RowItem("Второе окно расписания", "Необязательно: ЧЧ:ММ", Ui.Row(8, on2, off2)));
            stack.Children.Add(new Border { Height = 10 });
            var domain = Ui.Input("", null, false, false);
            domain.Width = 220;
            stack.Children.Add(Ui.RowItem("Домен в обход", "Добавить или убрать из list-general-user.txt", Ui.Row(8, domain,
                Ui.Ghost("Добавить", delegate
                {
                    var text = domain.Text;
                    if (string.IsNullOrWhiteSpace(text)) return;
                    if (_app.AddDomain(text)) _window.Rebuild();
                }),
                Ui.Ghost("Убрать", delegate
                {
                    if (_app.RemoveDomain(domain.Text)) _window.Rebuild();
                }))));
            stack.Children.Add(Ui.RowItem("MTU", _app.Cfg.Mtu > 0 ? _app.Cfg.Mtu + " байт" : "не определён", Ui.Ghost("Определить", delegate
            {
                _app.MeasureMtuNow();
                _window.Rebuild();
            })));
            return stack;
        }

        private static string NormalizeHotkey(string text)
        {
            if (string.IsNullOrEmpty(text)) return "";
            var value = text.Trim().ToUpperInvariant();
            if (value.Length != 1) return "";
            if (value[0] < 'A' || value[0] > 'Z') return "";
            return value;
        }

        private UIElement InterfaceRows()
        {
            var stack = new StackPanel();
            stack.Children.Add(Ui.RowItem("Язык", "Русский или английский интерфейс", Ui.Picker(new string[] { "Русский", "English" }, Loc.IsEnglish ? 1 : 0, delegate (int selected)
            {
                _app.Cfg.Lang = selected == 1 ? "en" : "ru";
                Loc.Set(_app.Cfg.Lang);
                _app.Save();
                _window.RebuildAll();
            })));
            stack.Children.Add(Ui.RowItem("Тема", "Тёмная или светлая", Ui.Segment(new string[] { "Тёмная", "Светлая" }, Theme.Dark ? 0 : 1, delegate (int selected)
            {
                bool dark = selected == 0;
                _app.Cfg.Theme = dark ? "dark" : "light";
                _app.Save();
                Theme.Set(dark);
                _window.RebuildAll();
            })));
            stack.Children.Add(SwitchRow("Запускать свёрнутым в трей", _app.Cfg.StartMinimized, delegate (bool value)
            {
                _app.Cfg.StartMinimized = value;
                _app.Save();
            }));
            stack.Children.Add(SwitchRow("Включать обход при старте", _app.Cfg.StartBypass, delegate (bool value)
            {
                _app.Cfg.StartBypass = value;
                _app.Save();
            }));
            return stack;
        }

        private UIElement AutostartRows()
        {
            var stack = new StackPanel();
            stack.Children.Add(Ui.RowItem("Автозапуск", "Задача планировщика с правами администратора — без запроса UAC", Ui.Switch(ConfigStore.AutostartEnabled(), delegate (bool value)
            {
                ConfigStore.ApplyAutostart(value, System.Reflection.Assembly.GetExecutingAssembly().Location, _app.Cfg.AutostartBoot);
                _app.Cfg.Autostart = value;
                _app.Save();
                string mode = ConfigStore.AutostartMode();
                _app.Log.Info(value
                    ? (mode == "task" ? "Автозапуск включён: задача планировщика с правами" : "Автозапуск включён без прав (задачу создать не удалось)")
                    : "Автозапуск выключен");
            })));
            var modes = new string[] { "при входе в систему", "при загрузке (до входа)" };
            int modeIndex = _app.Cfg.AutostartBoot ? 1 : 0;
            stack.Children.Add(Ui.RowItem("Когда запускать", "При загрузке обход поднимается до входа в Windows", Ui.Picker(modes, modeIndex, delegate (int selected)
            {
                _app.Cfg.AutostartBoot = selected == 1;
                _app.Save();
                if (ConfigStore.AutostartEnabled())
                {
                    ConfigStore.ApplyAutostart(true, System.Reflection.Assembly.GetExecutingAssembly().Location, _app.Cfg.AutostartBoot);
                }
                _app.Log.Info("Автозапуск: " + (_app.Cfg.AutostartBoot ? "при загрузке" : "при входе"));
            })));
            stack.Children.Add(SwitchRow("Сторожевая задача", "Раз в 5 минут проверяет, что программа запущена (если её закрыли — откроет снова)", _app.Cfg.AutoRestart, delegate (bool value)
            {
                _app.Cfg.AutoRestart = value;
                _app.Save();
                ConfigStore.ApplyWatchdogTask(value, System.Reflection.Assembly.GetExecutingAssembly().Location);
                _app.Log.Info(value ? "Сторожевая задача включена" : "Сторожевая задача выключена");
            }));
            stack.Children.Add(new Border { Height = 6 });
            stack.Children.Add(Ui.Small("Текущий режим: " + (ConfigStore.AutostartMode() == "task"
                ? ("задача с наивысшими правами" + (ConfigStore.AutostartAtBoot() ? " (при загрузке)" : " (при входе)"))
                : (ConfigStore.AutostartMode() == "run" ? "ключ Run без прав" : "выключен"))));
            return stack;
        }


        private UIElement ProgramRows()
        {
            var stack = new StackPanel();
            stack.Children.Add(Ui.RowItem("Версия", App.Version + " · нативная сборка", null));
            stack.Children.Add(Ui.RowItem("Мастер первого запуска", "Показать заново: папка zapret, драйвер, пресет",
                Ui.Ghost("Запустить", delegate
                {
                    _app.Cfg.WizardDone = false;
                    _app.Save();
                    var wizard = new WizardWindow(_app);
                    try { wizard.Owner = _window; } catch { }
                    wizard.ShowDialog();
                    _app.Save();
                    _window.Rebuild();
                })));
            stack.Children.Add(Ui.RowItem("Конфиг", _app.Store.ConfigPath, Ui.Ghost("Открыть", delegate
            {
                try { Process.Start(new ProcessStartInfo(_app.Store.ConfigPath) { UseShellExecute = true }); } catch { }
            })));
            stack.Children.Add(Ui.RowItem("Данные и журнал", _app.Store.DataDir, Ui.Ghost("Открыть папку", delegate { Kit.OpenPath(_app.Store.DataDir); })));
            stack.Children.Add(Ui.RowItem("История настроек", "Снимки config.json: видно отличия, можно вернуть", null));
            var snapshots = ConfigHistory.List(_app.Store.DataDir);
            if (snapshots.Count == 0)
            {
                stack.Children.Add(Ui.Small("снимков пока нет — они появятся после изменения настроек"));
            }
            else
            {
                int shownSnapshots = 0;
                foreach (var snapshot in snapshots)
                {
                    if (shownSnapshots >= 5) break;
                    shownSnapshots++;
                    var entry = snapshot;
                    stack.Children.Add(Ui.RowItem(entry.At.ToString("dd.MM HH:mm:ss"),
                        ConfigHistory.Diff(entry.Path, _app.Store.ConfigPath),
                        Ui.Ghost("Вернуть", delegate
                        {
                            string error;
                            if (_app.RestoreSnapshot(entry.Path, out error)) _app.RestartApp();
                            else _app.Log.Error("Возврат настроек: " + error);
                        })));
                }
            }
            stack.Children.Add(Ui.RowItem("Экспорт настроек", "Сохранить config.json в выбранный файл", Ui.Ghost("Экспорт", delegate
            {
                var dialog = new System.Windows.Forms.SaveFileDialog { Filter = "Настройки (*.json)|*.json", FileName = "zapret-settings.json" };
                if (dialog.ShowDialog() != System.Windows.Forms.DialogResult.OK) return;
                string error;
                if (!_app.ExportConfig(dialog.FileName, out error)) _app.Log.Error("Экспорт: " + error);
                _window.Rebuild();
            })));
            stack.Children.Add(Ui.RowItem("Импорт настроек", "Применить config.json и перезапустить программу", Ui.Ghost("Импорт", delegate
            {
                var dialog = new System.Windows.Forms.OpenFileDialog { Filter = "Настройки (*.json)|*.json|Все файлы|*.*" };
                if (dialog.ShowDialog() != System.Windows.Forms.DialogResult.OK) return;
                string error;
                if (_app.ImportConfig(dialog.FileName, out error)) _app.RestartApp();
                else _app.Log.Error("Импорт: " + error);
            })));
            var update = Updater.Available();
            if (!string.IsNullOrEmpty(update))
            {
                stack.Children.Add(Ui.RowItem("Обновление", "В папке update лежит версия " + update, Ui.Ghost("Установить", delegate
                {
                    string error;
                    if (Updater.Install(out error))
                    {
                        _app.Log.Info("Обновление до " + update + ": программа закроется и перезапустится");
                        _window.ExitApplication();
                    }
                    else
                    {
                        _app.Log.Error("Обновление не установлено: " + error);
                    }
                })));
            }
            else
            {
                stack.Children.Add(Ui.RowItem("Обновления", "Положите ZapretNative.exe в папку update рядом с программой", Ui.Ghost("Открыть папку", delegate { Kit.OpenPath(_app.Store.BaseDir); })));
            }
            var manifestUrl = Ui.Input(_app.Cfg.UpdateManifestUrl, delegate (string text)
            {
                _app.Cfg.UpdateManifestUrl = text.Trim();
                _app.Save();
            }, false, false);
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Автообновление", "JSON-манифест: version, url, sha256", Ui.Ghost("Проверить", delegate
            {
                var url = _app.Cfg.UpdateManifestUrl;
                if (string.IsNullOrEmpty(url))
                {
                    _app.Log.Warn("Автообновление: не задан адрес манифеста");
                    return;
                }
                _app.Log.Info("Автообновление: проверяю манифест…");
                Task.Factory.StartNew(delegate
                {
                    string error;
                    var manifest = AppUpdater.Fetch(url, out error);
                    if (manifest == null)
                    {
                        _app.Log.Warn("Автообновление: " + error);
                        return;
                    }
                    if (!AppUpdater.IsNewer(manifest))
                    {
                        _app.Log.Info("Автообновление: установлена последняя версия " + App.Version);
                        return;
                    }
                    if (!AppUpdater.Download(manifest, out error))
                    {
                        _app.Log.Error("Автообновление: " + error);
                        return;
                    }
                    _app.Log.Info("Автообновление " + manifest.Version + " скачано, SHA-256 совпал");
                    if (Updater.Install(out error)) _window.Dispatcher.BeginInvoke(new Action(delegate { _window.ExitApplication(); }));
                    else _app.Log.Error("Установка обновления: " + error);
                });
            })));
            stack.Children.Add(manifestUrl);
            stack.Children.Add(new Border { Height = 8 });

            stack.Children.Add(Ui.RowItem("Релизы", "Страница с версиями", Ui.Ghost("Открыть", delegate
            {
                try { Process.Start(new ProcessStartInfo("https://github.com/Blazeeers/bypass-tray/releases") { UseShellExecute = true }); } catch { }
            })));
            return stack;
        }

        private UIElement AdvancedRows()
        {
            var stack = new StackPanel();
            var incy = Ui.Input(_app.Incy.Exe, delegate (string text) { _app.Cfg.IncyExe = text; _app.Save(); }, false, false);
            stack.Children.Add(Ui.RowItem("INCY (VPN)", "Путь к incy.exe", Ui.Ghost("Выбрать", delegate
            {
                var dialog = new System.Windows.Forms.OpenFileDialog { Filter = "incy.exe|incy.exe|Все файлы|*.*", FileName = "incy.exe" };
                if (dialog.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                {
                    _app.Cfg.IncyExe = dialog.FileName;
                    _app.Save();
                    _window.Rebuild();
                }
            })));
            stack.Children.Add(incy);
            stack.Children.Add(Ui.Small(_app.Incy.Installed ? "incy.exe найден" : "incy.exe не найден — VPN и системный прокси не заработают"));
            var port = Ui.Input(_app.Incy.Port.ToString(), delegate (string text)
            {
                int value;
                if (int.TryParse(text, out value) && value > 0 && value < 65536) { _app.Cfg.IncyPort = value; _app.Save(); }
            }, false, false);
            port.Width = 120;
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Порт SOCKS5", "По умолчанию 10808", port));
            var tg = Ui.Input(_app.Cfg.TgExe, delegate (string text) { _app.Cfg.TgExe = text; _app.Save(); }, false, false);
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("tg-ws-proxy", "Путь к TgWsProxy_windows.exe",
                Ui.Row(8,
                    Ui.Ghost("Выбрать", delegate
                    {
                        var dialog = new System.Windows.Forms.OpenFileDialog { Filter = "TgWsProxy_windows.exe|TgWsProxy_windows.exe|Все файлы|*.*" };
                        if (dialog.ShowDialog() == System.Windows.Forms.DialogResult.OK)
                        {
                            _app.Cfg.TgExe = dialog.FileName;
                            _app.Save();
                            _window.Rebuild();
                        }
                    }),
                    Ui.Ghost(_app.Tg.Configured ? "Скачать заново" : "Скачать", delegate
                    {
                        _app.Log.Info("Скачиваю tg-ws-proxy с GitHub…");
                        Task.Factory.StartNew(delegate
                        {
                            string error;
                            if (_app.Tg.Download(out error))
                            {
                                _app.Save();
                                _app.Log.Info("tg-ws-proxy готов: " + _app.Cfg.TgExe);
                            }
                            else
                            {
                                _app.Log.Error("Скачивание tg-ws-proxy: " + error);
                            }
                            _window.Dispatcher.BeginInvoke(new Action(delegate { _window.Rebuild(); }));
                        });
                    }))));
            stack.Children.Add(tg);
            var tgPort = Ui.Input(_app.Cfg.TgPort.ToString(), delegate (string text)
            {
                int value;
                if (int.TryParse(text, out value) && value > 0 && value < 65536) { _app.Cfg.TgPort = value; _app.Save(); }
            }, false, false);
            tgPort.Width = 90;
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Порт Telegram-моста", "По умолчанию 1443", tgPort));
            var tgArgs = Ui.Input(_app.Cfg.TgArgs, delegate (string text) { _app.Cfg.TgArgs = text; _app.Save(); }, false, false);
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Аргументы tg-ws-proxy", "Передаются при запуске (необязательно)", null));
            stack.Children.Add(tgArgs);
            var tgLink = Ui.Input(_app.Cfg.TgLink, delegate (string text) { _app.Cfg.TgLink = text.Trim(); _app.Save(); }, false, false);
            stack.Children.Add(new Border { Height = 8 });
            stack.Children.Add(Ui.RowItem("Ссылка Telegram", "tg://proxy?… — ловится из вывода или вставляется вручную", null));
            stack.Children.Add(tgLink);
            stack.Children.Add(SwitchRow("Запускать мост при старте", _app.Cfg.TgAutoStart, delegate (bool value)
            {
                _app.Cfg.TgAutoStart = value;
                _app.Save();
            }));
            stack.Children.Add(SwitchRow("Перезапускать мост при падении", _app.Cfg.TgWatchdog, delegate (bool value)
            {
                _app.Cfg.TgWatchdog = value;
                _app.Save();
            }));
            return stack;
        }

        private UIElement SwitchRow(string title, bool value, Action<bool> changed)
        {
            return Ui.RowItem(title, null, Ui.Switch(value, changed));
        }

        /// <summary>Переключатель с подсказкой под названием.</summary>
        private UIElement SwitchRow(string title, string hint, bool value, Action<bool> changed)
        {
            return Ui.RowItem(title, hint, Ui.Switch(value, changed));
        }

        public void RefreshStatus()
        {
        }
    }
}
