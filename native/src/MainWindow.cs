using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shell;
using System.Windows.Threading;
using WinForms = System.Windows.Forms;

namespace ZapretNative
{
    /// <summary>Экран приложения: строит содержимое и умеет обновлять статусы без пересборки.</summary>
    public interface IScreen
    {
        UIElement Build();
        void RefreshStatus();
    }

    /// <summary>Главное окно: боковая навигация, шапка, экраны и значок в трее.</summary>
    public sealed class MainWindow : Window
    {
        private readonly App _app;
        private readonly DispatcherTimer _timer;
        private readonly Dictionary<string, Border> _navItems = new Dictionary<string, Border>();
        private readonly Dictionary<string, TextBlock> _navLabels = new Dictionary<string, TextBlock>();
        private readonly Dictionary<string, System.Windows.Shapes.Path> _navIcons = new Dictionary<string, System.Windows.Shapes.Path>();
        private ContentControl _content;
        private TextBlock _titleText;
        private TextBlock _subtitleText;
        private TextBlock _pillTitle;
        private TextBlock _pillSub;
        private Border _pillDot;
        private Border _maxButton;
        private IScreen _screen;
        private string _key = "home";
        private bool _exit;
        private WinForms.NotifyIcon _tray;
        private WinForms.ToolStripMenuItem _trayBypass;
        private WinForms.ToolStripMenuItem _trayVpn;
        private string _trayBypassText;
        private string _trayVpnText;
        private string _trayTip;
        private bool _trayHintShown;
        private System.Drawing.Icon _iconOn;
        private System.Drawing.Icon _iconOff;
        private bool _trayActive;
        private System.Windows.Interop.HwndSource _hwndSource;
        private bool _hotkeys;

        public MainWindow(App app)
        {
            _app = app;
            Title = "Запрет — обход блокировок";
            Width = app.Cfg.WindowWidth;
            Height = app.Cfg.WindowHeight;
            MinWidth = 1000;
            MinHeight = 660;
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.CanResize;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Background = Theme.P.Bg;
            UseLayoutRounding = true;
            SnapsToDevicePixels = true;
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Display);
            var chrome = new WindowChrome
            {
                CaptionHeight = 0,
                ResizeBorderThickness = new Thickness(6),
                GlassFrameThickness = new Thickness(0),
                UseAeroCaptionButtons = false
            };
            WindowChrome.SetWindowChrome(this, chrome);
            ApplyWindowIcon();
            BuildShell();
            BuildTray();
            _timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(1) };
            _timer.Tick += delegate { OnTick(); };
            _timer.Start();
            Microsoft.Win32.SystemEvents.PowerModeChanged += delegate (object sender, Microsoft.Win32.PowerModeChangedEventArgs e)
            {
                if (e.Mode == Microsoft.Win32.PowerModes.Resume) _app.OnPowerResume();
            };
            System.Net.NetworkInformation.NetworkChange.NetworkAddressChanged += delegate { _app.OnNetworkChanged(); };
            // Ctrl+K — командная палитра.
            PreviewKeyDown += delegate (object sender, KeyEventArgs e)
            {
                if (e.Key == Key.K && (Keyboard.Modifiers & ModifierKeys.Control) != 0)
                {
                    ShowPalette();
                    e.Handled = true;
                }
            };
            // Через 30 секунд работы версия считается «здоровой» — защита обновления снимается.
            var healthyTimer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(30) };
            healthyTimer.Tick += delegate
            {
                healthyTimer.Stop();
                UpdateGuard.MarkHealthy(_app.Store.DataDir);
            };
            healthyTimer.Start();
            Closing += OnClosing;
            StateChanged += delegate { UpdateMaximizeGlyph(); };
            SourceInitialized += delegate { InstallHotkeys(); };
            Loaded += delegate
            {
                if (_app.Cfg.StartMinimized) Hide();
                if (_app.OrphanOnStart)
                {
                    _app.Log.Warn("Обход DPI уже был запущен до старта программы — оставляю как есть, остановить можно на Главной");
                }
                if (_app.Cfg.StartBypass && _app.Elevated && !_app.Zapret.Running)
                {
                    _app.Log.Info("Старт с обходом: включаю пресет");
                    _app.ToggleBypass();
                    RefreshAll();
                }
            };
            Navigate("home");
            _app.Log.Info("Запрет " + App.Version + " запущен (" + (app.Elevated ? "с правами администратора" : "без прав администратора") + ")");
        }

        public App State
        {
            get { return _app; }
        }

        public void ShowFromTray()
        {
            Show();
            WindowState = WindowState.Normal;
            Activate();
        }

        /// <summary>Запуск подбора из ключа --scan (проверка без кликов по окну).</summary>
        public void StartScan()
        {
            _app.StartScanAndEnable();
            RefreshAll();
        }

        private void ApplyWindowIcon()
        {
            try
            {
                var resource = System.Windows.Application.GetResourceStream(new Uri("app.ico", UriKind.Relative));
                if (resource == null) return;
                using (var icon = new System.Drawing.Icon(resource.Stream))
                {
                    Icon = System.Windows.Interop.Imaging.CreateBitmapSourceFromHIcon(
                        icon.Handle,
                        new Int32Rect(0, 0, 0, 0),
                        System.Windows.Media.Imaging.BitmapSizeOptions.FromEmptyOptions());
                }
            }
            catch
            {
            }
        }

        private void BuildShell()
        {
            var root = new Border
            {
                Background = Theme.P.Bg,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1)
            };
            var shell = new Grid();
            shell.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(232) });
            shell.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var sidebar = BuildSidebar();
            Grid.SetColumn(sidebar, 0);
            shell.Children.Add(sidebar);
            var main = BuildMain();
            Grid.SetColumn(main, 1);
            shell.Children.Add(main);
            root.Child = shell;
            Content = root;
        }

        private UIElement BuildSidebar()
        {
            var outer = new Border
            {
                Background = Theme.P.Sidebar,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(0, 0, 1, 0)
            };
            var grid = new Grid();
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            var logo = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(18, 18, 18, 14) };
            var badge = new Border
            {
                Width = 34,
                Height = 34,
                CornerRadius = new CornerRadius(10),
                Background = Theme.P.GreenBg,
                Child = Ui.Icon("M12 2 L20 5 V11 C20 16 16.5 20.2 12 22 C7.5 20.2 4 16 4 11 V5 Z", 18, Theme.P.Green)
            };
            var name = new StackPanel { Margin = new Thickness(10, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
            name.Children.Add(new TextBlock { Text = "Запрет", FontSize = 16, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            name.Children.Add(new TextBlock { Text = "v" + App.Version + " · нативно", FontSize = 10.5, Foreground = Theme.P.TextMute });
            logo.Children.Add(badge);
            logo.Children.Add(name);
            Grid.SetRow(logo, 0);
            grid.Children.Add(logo);

            var nav = new StackPanel { Margin = new Thickness(10, 4, 10, 0) };
            nav.Children.Add(NavItem("home", Loc.T("Главная"), "M3 11 L12 3 L21 11 V21 H14 V14 H10 V21 H3 Z"));
            nav.Children.Add(NavItem("profiles", Loc.T("Профили"), "M3 3 H10 V10 H3 Z M14 3 H21 V10 H14 Z M3 14 H10 V21 H3 Z M14 14 H21 V21 H14 Z"));
            nav.Children.Add(NavItem("vpn", Loc.T("VPN"), "M12 2 L20 5 V11 C20 16 16.5 20.2 12 22 C7.5 20.2 4 16 4 11 V5 Z"));
            nav.Children.Add(NavItem("diagnostics", Loc.T("Диагностика"), "M2 12 H6 L9 5 L13 19 L16 12 H22"));
            nav.Children.Add(NavItem("journal", Loc.T("Журнал"), "M4 6 H20 M4 12 H20 M4 18 H14"));
            nav.Children.Add(NavItem("settings", Loc.T("Настройки"), "M4 7 H20 M4 12 H20 M4 17 H20"));
            Grid.SetRow(nav, 1);
            grid.Children.Add(nav);

            var footer = new StackPanel { Margin = new Thickness(12, 0, 12, 14) };
            var pill = new Border
            {
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(12),
                Padding = new Thickness(12, 10, 12, 10),
                Margin = new Thickness(0, 0, 0, 8)
            };
            var pillGrid = new Grid();
            pillGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            pillGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            _pillDot = Ui.Dot(Theme.P.TextMute, 8);
            _pillDot.Margin = new Thickness(0, 0, 8, 0);
            Grid.SetColumn(_pillDot, 0);
            pillGrid.Children.Add(_pillDot);
            var pillText = new StackPanel();
            _pillTitle = new TextBlock { Text = Loc.T("Прямой путь"), FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text };
            _pillSub = new TextBlock { Text = Loc.T("обход выключен"), FontSize = 10.5, Foreground = Theme.P.TextMute };
            pillText.Children.Add(_pillTitle);
            pillText.Children.Add(_pillSub);
            Grid.SetColumn(pillText, 1);
            pillGrid.Children.Add(pillText);
            pill.Child = pillGrid;
            footer.Children.Add(pill);
            footer.Children.Add(Ui.Ghost("Свернуть в трей", HideToTray));
            Grid.SetRow(footer, 2);
            grid.Children.Add(footer);

            outer.Child = grid;
            return outer;
        }

        private Border NavItem(string key, string title, string iconData)
        {
            var icon = Ui.Icon(iconData, 17, Theme.P.TextDim);
            icon.VerticalAlignment = VerticalAlignment.Center;
            var label = new TextBlock
            {
                Text = title,
                FontSize = 13,
                Foreground = Theme.P.TextDim,
                Margin = new Thickness(10, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center
            };
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            row.Children.Add(icon);
            row.Children.Add(label);
            var item = new Border
            {
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(12, 9, 12, 9),
                Margin = new Thickness(0, 2, 0, 2),
                Child = row,
                Cursor = Cursors.Hand,
                Background = Brushes.Transparent
            };
            item.MouseEnter += delegate
            {
                if (_key != key) item.Background = Theme.P.Hover;
            };
            item.MouseLeave += delegate
            {
                if (_key != key) item.Background = Brushes.Transparent;
            };
            item.MouseLeftButtonUp += delegate { Navigate(key); };
            Ui.MakeKeyboardButton(item, delegate { Navigate(key); });
            _navItems[key] = item;
            _navLabels[key] = label;
            _navIcons[key] = icon;
            return item;
        }

        private UIElement BuildMain()
        {
            var grid = new Grid();
            grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(64) });
            grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            var header = BuildHeader();
            Grid.SetRow(header, 0);
            grid.Children.Add(header);
            _content = new ContentControl();
            var body = new Border { Padding = new Thickness(24, 10, 24, 18), Child = _content };
            Grid.SetRow(body, 1);
            grid.Children.Add(body);
            return grid;
        }

        private UIElement BuildHeader()
        {
            var border = new Border
            {
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(0, 0, 0, 1),
                Background = Theme.P.Bg,
                Padding = new Thickness(24, 0, 12, 0)
            };
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

            var titles = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            _titleText = new TextBlock { Text = "Главная", FontSize = 19, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text };
            _subtitleText = new TextBlock { Text = "Схема подключения и проверки", FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 2, 0, 0) };
            titles.Children.Add(_titleText);
            titles.Children.Add(_subtitleText);
            titles.MouseLeftButtonDown += delegate (object sender, MouseButtonEventArgs e)
            {
                if (e.ClickCount == 2)
                {
                    ToggleMaximize();
                    return;
                }
                try { DragMove(); }
                catch { }
            };
            Grid.SetColumn(titles, 0);
            grid.Children.Add(titles);

            var right = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Center };
            var theme = Ui.IconButton("M15 3 A9 9 0 1 0 21 15 A7 7 0 0 1 15 3 Z", "Светлая или тёмная тема", ToggleTheme);
            right.Children.Add(theme);
            var off = Ui.Ghost("Отключить всё", delegate
            {
                _app.Zapret.Stop();
                _app.Incy.Stop();
                _app.Log.Info("Всё выключено: обход, VPN, прокси");
                Rebuild();
            });
            off.Margin = new Thickness(8, 0, 0, 0);
            off.VerticalAlignment = VerticalAlignment.Center;
            right.Children.Add(off);
            // Явный выход: отключает обход и VPN и закрывает программу вместе с треем,
            // иначе крестик только прячет окно в трей.
            var quit = Ui.Ghost("Выход", delegate { ExitApplication(); });
            quit.Margin = new Thickness(8, 0, 12, 0);
            quit.VerticalAlignment = VerticalAlignment.Center;
            quit.ToolTip = "Отключить обход и VPN и закрыть программу";
            right.Children.Add(quit);
            right.Children.Add(WindowButton("M5 12 H19", false, delegate { WindowState = WindowState.Minimized; }));
            _maxButton = WindowButton("M6 6 H18 V18 H6 Z", false, ToggleMaximize);
            right.Children.Add(_maxButton);
            right.Children.Add(WindowButton("M6 6 L18 18 M18 6 L6 18", true, delegate { Close(); }));
            Grid.SetColumn(right, 1);
            grid.Children.Add(right);

            border.Child = grid;
            return border;
        }

        private Border WindowButton(string glyph, bool danger, Action click)
        {
            var icon = Ui.Icon(glyph, 11, Theme.P.TextDim, 1.5);
            icon.HorizontalAlignment = HorizontalAlignment.Center;
            icon.VerticalAlignment = VerticalAlignment.Center;
            var button = new Border
            {
                Width = 38,
                Height = 30,
                CornerRadius = new CornerRadius(8),
                Background = Brushes.Transparent,
                Child = icon,
                Cursor = Cursors.Hand,
                Margin = new Thickness(2, 0, 2, 0)
            };
            button.MouseEnter += delegate
            {
                button.Background = danger ? Theme.P.RedBg : Theme.P.Hover;
                icon.Stroke = danger ? Theme.P.Red : Theme.P.Text;
            };
            button.MouseLeave += delegate
            {
                button.Background = Brushes.Transparent;
                icon.Stroke = Theme.P.TextDim;
            };
            button.MouseLeftButtonUp += delegate
            {
                if (click != null) click();
            };
            return button;
        }

        private void ToggleMaximize()
        {
            WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
        }

        private void UpdateMaximizeGlyph()
        {
            if (_maxButton == null) return;
            var icon = _maxButton.Child as System.Windows.Shapes.Path;
            if (icon == null) return;
            icon.Data = Geometry.Parse(WindowState == WindowState.Maximized ? "M8 8 H16 V16 H8 Z M4 4 H12" : "M6 6 H18 V18 H6 Z");
        }

        private void ToggleTheme()
        {
            bool dark = !Theme.Dark;
            _app.Cfg.Theme = dark ? "dark" : "light";
            _app.Save();
            Theme.Set(dark);
            RebuildAll();
        }

        /// <summary>Пересобрать окно целиком: нужно после смены темы, иначе старая палитра остаётся в рамке.</summary>
        public void RebuildAll()
        {
            _navItems.Clear();
            _navLabels.Clear();
            _navIcons.Clear();
            _content = null;
            _pillTitle = null;
            _pillSub = null;
            _pillDot = null;
            BuildShell();
            Navigate(_key);
        }

        private void BuildTray()
        {
            _tray = new WinForms.NotifyIcon();
            _iconOff = MakeTrayIcon(false);
            _iconOn = MakeTrayIcon(true);
            _tray.Icon = _iconOff;
            _tray.Text = "Запрет — обход блокировок";
            _tray.Visible = true;
            var menu = new WinForms.ContextMenuStrip();
            var open = menu.Items.Add(Loc.T("Открыть окно"));
            open.Click += delegate { ShowFromTray(); };
            var commands = menu.Items.Add("Команды… (Ctrl+K)");
            commands.Click += delegate { ShowFromTray(); ShowPalette(); };
            menu.Items.Add(new WinForms.ToolStripSeparator());
            menu.Items.Add(new WinForms.ToolStripSeparator());
            _trayBypass = new WinForms.ToolStripMenuItem("Обход DPI");
            _trayBypass.Click += delegate { _app.ToggleBypass(); RefreshTray(); RefreshAll(); };
            menu.Items.Add(_trayBypass);
            _trayVpn = new WinForms.ToolStripMenuItem("VPN");
            _trayVpn.Click += delegate { _app.ToggleVpn(); RefreshTray(); RefreshAll(); };
            menu.Items.Add(_trayVpn);
            menu.Items.Add(new WinForms.ToolStripSeparator());
            var restart = menu.Items.Add(Loc.T("Перезапустить Discord"));
            restart.Click += delegate { _app.RestartDiscord(); };
            menu.Items.Add(new WinForms.ToolStripSeparator());
            var exit = menu.Items.Add(Loc.T("Выход"));
            exit.Click += delegate { ExitApplication(); };
            _tray.ContextMenuStrip = menu;
            _tray.DoubleClick += delegate { ShowFromTray(); };
            RefreshTray();
        }

        private void RefreshTray()
        {
            if (_tray == null) return;
            bool active = _app.Zapret.Running || _app.Incy.Running || _app.Starting;
            if (active != _trayActive)
            {
                _trayActive = active;
                try { _tray.Icon = active ? (_iconOn ?? (_iconOn = MakeTrayIcon(true))) : (_iconOff ?? (_iconOff = MakeTrayIcon(false))); }
                catch { }
            }
            string bypassText = Loc.T(_app.Zapret.Running ? "Выключить обход DPI" : "Включить обход DPI");
            if (_trayBypassText != bypassText)
            {
                _trayBypassText = bypassText;
                _trayBypass.Text = bypassText;
            }
            string vpnText = Loc.T(_app.Incy.Running ? "Отключить VPN" : "Подключить VPN");
            if (_trayVpnText != vpnText)
            {
                _trayVpnText = vpnText;
                _trayVpn.Text = vpnText;
            }
            string tip = "Запрет · " + _app.ModeText;
            if (_trayTip != tip)
            {
                _trayTip = tip;
                _tray.Text = tip;
            }
        }

        /// <summary>Значок трея: зелёный щит при включённом обходе, серый при выключенном.</summary>
        private static System.Drawing.Icon MakeTrayIcon(bool active)
        {
            var bitmap = new System.Drawing.Bitmap(32, 32);
            using (var graphics = System.Drawing.Graphics.FromImage(bitmap))
            {
                graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                graphics.Clear(System.Drawing.Color.Transparent);
                using (var back = new System.Drawing.SolidBrush(System.Drawing.Color.FromArgb(255, 23, 27, 35)))
                {
                    graphics.FillEllipse(back, 1, 1, 30, 30);
                }
                using (var shield = new System.Drawing.SolidBrush(active
                    ? System.Drawing.Color.FromArgb(255, 61, 220, 151)
                    : System.Drawing.Color.FromArgb(255, 130, 140, 155)))
                {
                    var points = new System.Drawing.PointF[]
                    {
                        new System.Drawing.PointF(16, 7), new System.Drawing.PointF(24, 10), new System.Drawing.PointF(24, 16),
                        new System.Drawing.PointF(16, 25), new System.Drawing.PointF(8, 16), new System.Drawing.PointF(8, 10)
                    };
                    graphics.FillPolygon(shield, points);
                }
            }
            IntPtr handle = bitmap.GetHicon();
            try
            {
                using (var temp = System.Drawing.Icon.FromHandle(handle))
                {
                    return (System.Drawing.Icon)temp.Clone();
                }
            }
            finally
            {
                bitmap.Dispose();
            }
        }

        private void HideToTray()
        {
            Hide();
            if (!_trayHintShown && _tray != null)
            {
                _trayHintShown = true;
                _tray.BalloonTipTitle = "Запрет работает в трее";
                _tray.BalloonTipText = "Окно можно открыть двойным щелчком по значку.";
                try { _tray.ShowBalloonTip(2500); }
                catch { }
            }
        }

        private void OnClosing(object sender, System.ComponentModel.CancelEventArgs e)
        {
            if (_exit) return;
            e.Cancel = true;
            HideToTray();
        }

        /// <summary>Всплывающее уведомление в трее.</summary>
        public void ShowToast(string title, string text)
        {
            if (!Dispatcher.CheckAccess())
            {
                Dispatcher.BeginInvoke(new Action(delegate { ShowToast(title, text); }));
                return;
            }
            if (_tray == null) return;
            try
            {
                _tray.ShowBalloonTip(3000, title, text, WinForms.ToolTipIcon.Info);
            }
            catch
            {
            }
        }

        /// <summary>Глобальные горячие клавиши: Ctrl+Alt+Z — обход, +V — VPN, +D — Discord.</summary>
        /// <summary>Снять ранее зарегистрированные горячие клавиши.</summary>
        public void RemoveHotkeys()
        {
            try
            {
                var helper = new System.Windows.Interop.WindowInteropHelper(this);
                Hotkeys.Unregister(helper.Handle, 9001);
                Hotkeys.Unregister(helper.Handle, 9002);
                Hotkeys.Unregister(helper.Handle, 9003);
                _hotkeys = false;
            }
            catch
            {
            }
        }

        /// <summary>Зарегистрировать горячие клавиши (повторный вызов безопасен).</summary>
        public void InstallHotkeys()
        {
            if (!_app.Cfg.Hotkeys)
            {
                RemoveHotkeys();
                return;
            }
            RemoveHotkeys();
            try
            {
                var helper = new System.Windows.Interop.WindowInteropHelper(this);
                _hwndSource = System.Windows.Interop.HwndSource.FromHwnd(helper.Handle);
                if (_hwndSource == null) return;
                _hwndSource.AddHook(WndProc);
                int mods = Hotkeys.ModControl | Hotkeys.ModAlt;
                bool ok1 = Hotkeys.Register(helper.Handle, 9001, mods, 0x5A); // Z
                bool ok2 = Hotkeys.Register(helper.Handle, 9002, mods, 0x56); // V
                bool ok3 = Hotkeys.Register(helper.Handle, 9003, mods, 0x44); // D
                _hotkeys = ok1 || ok2 || ok3;
                _app.Log.Info(_hotkeys
                    ? "Горячие клавиши: Ctrl+Alt+Z обход, Ctrl+Alt+V VPN, Ctrl+Alt+D Discord"
                    : "Горячие клавиши заняты другой программой");
            }
            catch (Exception ex)
            {
                _app.Log.Warn("Горячие клавиши не зарегистрированы: " + ex.Message);
            }
        }

        private IntPtr WndProc(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam, ref bool handled)
        {
            const int WmHotkey = 0x0312;
            if (msg != WmHotkey) return IntPtr.Zero;
            int id = wParam.ToInt32();
            handled = true;
            if (id == 9001) _app.ToggleBypass();
            else if (id == 9002) _app.ToggleVpn();
            else if (id == 9003) _app.RestartDiscord();
            RefreshAll();
            return IntPtr.Zero;
        }

        /// <summary>Мастер первого запуска.</summary>
        public void ShowWizard()
        {
            try
            {
                var wizard = new WizardWindow(_app) { Owner = this };
                wizard.ShowDialog();
                RebuildAll();
            }
            catch (Exception ex)
            {
                _app.Log.Warn("Мастер первого запуска не открылся: " + ex.Message);
            }
        }

        public void ExitApplication()
        {
            _exit = true;
            RemoveHotkeys();
            try { _app.Shutdown(true); }
            catch { }
            try
            {
                _app.Cfg.WindowWidth = (int)Math.Max(1000, RestoreBounds.Width);
                _app.Cfg.WindowHeight = (int)Math.Max(660, RestoreBounds.Height);
                _app.Save();
            }
            catch
            {
            }
            try
            {
                if (_tray != null)
                {
                    _tray.Visible = false;
                    _tray.Dispose();
                    _tray = null;
                }
            }
            catch
            {
            }
            System.Windows.Application.Current.Shutdown();
        }
        /// <summary>Командная палитра Ctrl+K.</summary>
        public void ShowPalette()
        {
            try
            {
                var palette = new PaletteWindow(this, _app) { Owner = this };
                palette.ShowDialog();
            }
            catch (Exception ex)
            {
                _app.Log.Warn("Палитра не открылась: " + ex.Message);
            }
        }


        public void Navigate(string key)
        {
            _key = key;
            foreach (var pair in _navItems)
            {
                bool active = pair.Key == key;
                pair.Value.Background = active ? Theme.P.Selected : Brushes.Transparent;
                _navLabels[pair.Key].Foreground = active ? Theme.P.Text : Theme.P.TextDim;
                _navLabels[pair.Key].FontWeight = active ? FontWeights.SemiBold : FontWeights.Normal;
                _navIcons[pair.Key].Stroke = active ? Theme.P.Green : Theme.P.TextDim;
            }
            switch (key)
            {
                case "profiles":
                    _titleText.Text = Loc.T("Профили");
                    _subtitleText.Text = Loc.T("Сервисы, игры и стримы: что включает профиль");
                    break;
                case "vpn":
                    _titleText.Text = Loc.T("VPN");
                    _subtitleText.Text = Loc.T("Серверы, подключение и Telegram");
                    break;
                case "diagnostics":
                    _titleText.Text = Loc.T("Диагностика");
                    _subtitleText.Text = Loc.T("Что не так и что с этим делать");
                    break;
                case "journal":
                    _titleText.Text = Loc.T("Журнал");
                    _subtitleText.Text = Loc.T("Всё, что делает программа");
                    break;
                case "settings":
                    _titleText.Text = Loc.T("Настройки");
                    _subtitleText.Text = Loc.T("Соединение, обход, интерфейс, автозапуск");
                    break;
                default:
                    _titleText.Text = Loc.T("Главная");
                    _subtitleText.Text = Loc.T("Схема подключения и проверки");
                    break;
            }
            Rebuild();
        }

        public void Rebuild()
        {
            // Пересборка экрана не должна сбрасывать прокрутку: после тумблера в настройках
            // страница остаётся на том же месте.
            var focusedBox = Keyboard.FocusedElement as TextBox;
            double offset = 0;
            var oldScroll = _content == null ? null : _content.Content as ScrollViewer;
            if (oldScroll != null) offset = oldScroll.VerticalOffset;
            _screen = CreateScreen(_key);
            if (_screen == null) return;
            _content.Content = _screen.Build();
            RefreshStatus();
            if (offset > 0)
            {
                var newScroll = _content.Content as ScrollViewer;
                if (newScroll != null) newScroll.ScrollToVerticalOffset(offset);
            }
            if (focusedBox != null)
            {
                var box = FindFirstTextBox(_content);
                if (box != null)
                {
                    Dispatcher.BeginInvoke(new Action(delegate
                    {
                        box.Focus();
                        box.CaretIndex = box.Text != null ? box.Text.Length : 0;
                    }));
                }
            }
        }

        private static TextBox FindFirstTextBox(DependencyObject node)
        {
            if (node == null) return null;
            var box = node as TextBox;
            if (box != null) return box;
            int count = System.Windows.Media.VisualTreeHelper.GetChildrenCount(node);
            for (int i = 0; i < count; i++)
            {
                var found = FindFirstTextBox(System.Windows.Media.VisualTreeHelper.GetChild(node, i));
                if (found != null) return found;
            }
            return null;
        }

        private IScreen CreateScreen(string key)
        {
            switch (key)
            {
                case "profiles": return new ProfilesScreen(_app, this);
                case "vpn": return new VpnScreen(_app, this);
                case "diagnostics": return new DiagnosticsScreen(_app, this);
                case "journal": return new JournalScreen(_app, this);
                case "settings": return new SettingsScreen(_app, this);
                default: return new DashboardScreen(_app, this);
            }
        }

        public void RefreshAll()
        {
            RefreshStatus();
            if (_screen != null) _screen.RefreshStatus();
            RefreshTray();
        }

        private DateTime _lastTickError = DateTime.MinValue;

        private void OnTick()
        {
            try
            {
                _app.Watch();
                RefreshStatus();
                if (_screen != null) _screen.RefreshStatus();
                RefreshTray();
            }
            catch (Exception ex)
            {
                // Тик не должен ронять окно: пишем причину не чаще раза в минуту.
                if ((DateTime.Now - _lastTickError).TotalSeconds > 60)
                {
                    _lastTickError = DateTime.Now;
                    _app.Log.Warn("Сбой обновления интерфейса: " + ex.Message);
                }
            }
        }

        public void RefreshStatus()
        {
            if (_pillTitle == null) return;
            Ui.SetText(_pillTitle, _app.ModeText);
            if (_app.Starting)
            {
                Ui.SetText(_pillSub, Loc.T("запуск обхода…"));
                Ui.SetBrush(_pillDot, Theme.P.Amber);
            }
            else if (_app.Zapret.Running)
            {
                Ui.SetText(_pillSub, Loc.T("обход включён"));
                Ui.SetBrush(_pillDot, Theme.P.Green);
            }
            else if (_app.Incy.Running)
            {
                Ui.SetText(_pillSub, Loc.T("только VPN"));
                Ui.SetBrush(_pillDot, Theme.P.Blue);
            }
            else
            {
                Ui.SetText(_pillSub, Loc.T("обход выключен"));
                Ui.SetBrush(_pillDot, Theme.P.TextMute);
            }
        }

        /// <summary>Перезапуск через UAC: экран диагностики предлагает это без прав.</summary>
        public void RestartElevated()
        {
            try
            {
                var info = new ProcessStartInfo
                {
                    FileName = Process.GetCurrentProcess().MainModule.FileName,
                    UseShellExecute = true,
                    Verb = "runas"
                };
                Process.Start(info);
                ExitApplication();
            }
            catch (Exception ex)
            {
                _app.Log.Warn("Перезапуск от администратора отменён: " + ex.Message);
            }
        }
    }
}
