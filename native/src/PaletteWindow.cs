using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace ZapretNative
{
    /// <summary>Командная палитра (Ctrl+K): действия приложения в одном списке.</summary>
    public sealed class PaletteWindow : Window
    {
        private sealed class PaletteAction
        {
            public string Title = "";
            public string Hint = "";
            public Action Run;
        }

        private readonly MainWindow _window;
        private readonly App _app;
        private TextBox _query;
        private ListBox _list;
        private readonly List<PaletteAction> _actions = new List<PaletteAction>();
        private readonly List<PaletteAction> _filtered = new List<PaletteAction>();

        public PaletteWindow(MainWindow window, App app)
        {
            _window = window;
            _app = app;
            Title = "Команды";
            Width = 620;
            Height = 440;
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterOwner;
            Background = Theme.P.Bg;
            var chrome = new System.Windows.Shell.WindowChrome
            {
                CaptionHeight = 0,
                ResizeBorderThickness = new Thickness(0),
                GlassFrameThickness = new Thickness(0)
            };
            System.Windows.Shell.WindowChrome.SetWindowChrome(this, chrome);
            BuildActions();
            BuildUi();
            Filter("");
        }

        private void BuildActions()
        {
            Add("Включить / выключить обход", "Z", delegate { _app.ToggleBypass(); });
            Add("Подобрать пресет и включить", "скан", delegate { _app.StartScanAndEnable(); });
            Add("Диагноз DPI", "объяснить блокировки", delegate { _app.Diagnose(); });
            Add("Отчёт «плохо работает»", "собрать файл для разбора", delegate
            {
                var path = _app.ExportProblemReport();
                if (!string.IsNullOrEmpty(path)) Kit.OpenPath(_app.Store.DataDir);
            });
            Add("Чёрный ящик", "журнал и состояние в файл", delegate { _app.DumpBlackBox(); });
            Add("Главная", "", delegate { _window.Navigate("home"); });
            Add("Профили", "", delegate { _window.Navigate("profiles"); });
            Add("VPN", "", delegate { _window.Navigate("vpn"); });
            Add("Диагностика", "", delegate { _window.Navigate("diagnostics"); });
            Add("Журнал", "", delegate { _window.Navigate("journal"); });
            Add("Настройки", "история, сеть, язык", delegate { _window.Navigate("settings"); });
            Add("Перезапустить Discord", "", delegate
            {
                try { _app.RestartDiscord(); } catch { }
            });
            Add("Копировать ссылку Telegram", "", delegate
            {
                if (!string.IsNullOrEmpty(_app.Tg.Link)) Kit.Copy(_app.Tg.Link);
            });
            Add("Открыть папку данных", "", delegate { Kit.OpenPath(_app.Store.DataDir); });
            Add("Открыть папку zapret", "", delegate { Kit.OpenPath(_app.Cfg.ZapretDir); });
        }

        private void Add(string title, string hint, Action run)
        {
            _actions.Add(new PaletteAction { Title = title, Hint = hint, Run = run });
        }

        private void BuildUi()
        {
            var root = new Border
            {
                Background = Theme.P.Bg,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(14)
            };
            var grid = new Grid();
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            _query = new TextBox
            {
                FontSize = 15,
                Padding = new Thickness(10, 8, 10, 8),
                Background = Theme.P.Raised,
                Foreground = Theme.P.Text,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CaretBrush = Theme.P.Text
            };
            _query.TextChanged += delegate { Filter(_query.Text); };
            Grid.SetRow(_query, 0);
            grid.Children.Add(_query);

            _list = new ListBox
            {
                Margin = new Thickness(0, 10, 0, 0),
                Background = Brushes.Transparent,
                BorderThickness = new Thickness(0),
                Foreground = Theme.P.Text,
                FontSize = 13.5
            };
            _list.MouseDoubleClick += delegate { Invoke(); };
            Grid.SetRow(_list, 1);
            grid.Children.Add(_list);

            var hint = new TextBlock
            {
                Text = "Enter — выполнить · Esc — закрыть · ↑↓ — выбор",
                FontSize = 10.5,
                Foreground = Theme.P.TextMute,
                Margin = new Thickness(2, 8, 0, 0)
            };
            Grid.SetRow(hint, 2);
            grid.Children.Add(hint);

            root.Child = grid;
            Content = root;
            PreviewKeyDown += OnKey;
            MouseLeftButtonDown += delegate { try { DragMove(); } catch { } };
        }

        private void Filter(string text)
        {
            _filtered.Clear();
            var query = (text ?? "").Trim().ToLowerInvariant();
            foreach (var action in _actions)
            {
                if (query.Length == 0 ||
                    action.Title.ToLowerInvariant().IndexOf(query, StringComparison.Ordinal) >= 0 ||
                    action.Hint.ToLowerInvariant().IndexOf(query, StringComparison.Ordinal) >= 0)
                {
                    _filtered.Add(action);
                }
            }
            _list.Items.Clear();
            foreach (var action in _filtered)
            {
                var item = new TextBlock
                {
                    Text = string.IsNullOrEmpty(action.Hint) ? action.Title : action.Title + "  ·  " + action.Hint,
                    Foreground = Theme.P.Text,
                    FontSize = 13.5,
                    Padding = new Thickness(4, 6, 4, 6)
                };
                _list.Items.Add(item);
            }
            if (_list.Items.Count > 0) _list.SelectedIndex = 0;
            _query.Focus();
        }

        private void OnKey(object sender, KeyEventArgs e)
        {
            if (e.Key == Key.Escape)
            {
                Close();
                e.Handled = true;
            }
            else if (e.Key == Key.Enter)
            {
                Invoke();
                e.Handled = true;
            }
            else if (e.Key == Key.Down)
            {
                if (_list.SelectedIndex < _list.Items.Count - 1) _list.SelectedIndex++;
                e.Handled = true;
            }
            else if (e.Key == Key.Up)
            {
                if (_list.SelectedIndex > 0) _list.SelectedIndex--;
                e.Handled = true;
            }
        }

        private void Invoke()
        {
            var index = _list.SelectedIndex;
            if (index < 0 || index >= _filtered.Count) return;
            var action = _filtered[index];
            Close();
            try { action.Run(); }
            catch (Exception ex) { _app.Log.Warn("Команда не выполнена: " + ex.Message); }
        }
    }
}
