using System;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace ZapretNative
{
    /// <summary>
    /// Мастер первого запуска: папка zapret, проверка драйвера и первый подбор.
    /// Показывается один раз (флаг WizardDone).
    /// </summary>
    public sealed class WizardWindow : Window
    {
        private readonly App _app;
        private int _step;
        private TextBlock _title;
        private TextBlock _body;
        private TextBlock _status;
        private Border _next;
        private Border _back;
        private Border _download;
        private TextBlock _nextText;

        public WizardWindow(App app)
        {
            _app = app;
            Title = "Запрет — первый запуск";
            Width = 620;
            Height = 420;
            WindowStartupLocation = WindowStartupLocation.CenterOwner;
            ResizeMode = ResizeMode.NoResize;
            WindowStyle = WindowStyle.None;
            Background = Theme.P.Bg;
            var chrome = new System.Windows.Shell.WindowChrome
            {
                CaptionHeight = 0,
                ResizeBorderThickness = new Thickness(0),
                GlassFrameThickness = new Thickness(0)
            };
            System.Windows.Shell.WindowChrome.SetWindowChrome(this, chrome);
            BuildUi();
            Render();
            Closing += delegate
            {
                if (!_app.Cfg.WizardDone)
                {
                    _app.Cfg.WizardDone = true;
                    _app.Save();
                    _app.Log.Info("Мастер первого запуска закрыт без завершения — больше не показываем");
                }
            };
        }

        private void BuildUi()
        {
            var root = new Grid { Margin = new Thickness(26) };
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            var titleRow = new Grid();
            titleRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            titleRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            _title = new TextBlock
            {
                FontSize = 22,
                FontWeight = FontWeights.SemiBold,
                Foreground = Theme.P.Text,
                VerticalAlignment = VerticalAlignment.Center
            };
            // Тянуть окно можно только за заголовок: иначе DragMove на всём окне
            // съедал нажатия кнопок и мастер нельзя было пропустить.
            _title.MouseLeftButtonDown += delegate { try { DragMove(); } catch { } };
            Grid.SetColumn(_title, 0);
            titleRow.Children.Add(_title);
            var close = Ui.IconButton("M6 6 L18 18 M18 6 L6 18", "Закрыть", delegate { Finish(false); });
            close.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(close, 1);
            titleRow.Children.Add(close);
            Grid.SetRow(titleRow, 0);
            root.Children.Add(titleRow);

            var content = new StackPanel { Margin = new Thickness(0, 16, 0, 0) };
            _body = new TextBlock { FontSize = 13, Foreground = Theme.P.TextDim, TextWrapping = TextWrapping.Wrap, LineHeight = 20 };
            content.Children.Add(_body);
            _status = new TextBlock { FontSize = 12, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 14, 0, 0), TextWrapping = TextWrapping.Wrap };
            content.Children.Add(_status);
            var pick = Ui.Ghost("Выбрать папку zapret", ChooseFolder);
            pick.Margin = new Thickness(0, 16, 0, 0);
            pick.HorizontalAlignment = HorizontalAlignment.Left;
            content.Children.Add(pick);
            // Скачивание избавляет от поиска архива вручную: берём последний релиз zapret.
            _download = Ui.Ghost("Скачать zapret", delegate { DownloadZapret(); });
            _download.Margin = new Thickness(0, 8, 0, 0);
            _download.HorizontalAlignment = HorizontalAlignment.Left;
            content.Children.Add(_download);
            var folder = Ui.Ghost("Открыть папку данных", delegate { Kit.OpenPath(_app.Store.DataDir); });
            folder.Margin = new Thickness(0, 8, 0, 0);
            folder.HorizontalAlignment = HorizontalAlignment.Left;
            content.Children.Add(folder);
            Grid.SetRow(content, 1);
            root.Children.Add(content);

            var actions = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 18, 0, 0) };
            _back = Ui.Ghost("Назад", delegate { if (_step > 0) { _step--; Render(); } });
            _back.Margin = new Thickness(0, 0, 10, 0);
            actions.Children.Add(_back);
            var skip = Ui.Ghost("Пропустить", delegate { Finish(false); });
            skip.Margin = new Thickness(0, 0, 10, 0);
            actions.Children.Add(skip);
            _next = Ui.ButtonP("Далее", true, delegate
            {
                if (_step >= 3) { Finish(true); return; }
                _step++;
                Render();
            });
            _nextText = _next.Child as TextBlock;
            actions.Children.Add(_next);
            Grid.SetRow(actions, 2);
            root.Children.Add(actions);

            Content = root;
            // Esc закрывает мастер как «Пропустить»: на случай, если кнопки не под рукой.
            PreviewKeyDown += delegate (object sender, KeyEventArgs e)
            {
                if (e.Key == Key.Escape)
                {
                    e.Handled = true;
                    Finish(false);
                }
            };
        }

        /// <summary>Скачать последний zapret с GitHub и сразу подключить папку.</summary>
        private void DownloadZapret()
        {
            if (_download == null) return;
            _download.Background = Theme.P.Hover;
            _status.Text = "Скачиваю последний zapret с GitHub…";
            string current = _app.Cfg.ZapretDir;
            if (string.IsNullOrEmpty(current))
            {
                var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Zapret");
                Directory.CreateDirectory(root);
                current = Path.Combine(root, "zapret");
            }
            Task.Factory.StartNew(delegate
            {
                string error;
                var target = ZapretUpdater.DownloadAndPrepare(current, out error, delegate (string message) { });
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (_download != null) _download.Background = Brushes.Transparent;
                    if (string.IsNullOrEmpty(target))
                    {
                        _status.Text = "Не удалось скачать: " + (string.IsNullOrEmpty(error) ? "неизвестная ошибка" : error);
                        return;
                    }
                    _app.Cfg.ZapretDir = target;
                    _app.Cfg.Presets.Clear();
                    _app.Cfg.Presets.AddRange(_app.Zapret.ScanPresets());
                    if (_app.Cfg.Presets.Count > 0 && !_app.Cfg.Presets.Contains(_app.Cfg.Preset))
                    {
                        _app.Cfg.Preset = _app.Cfg.Presets.Contains("general.bat") ? "general.bat" : _app.Cfg.Presets[0];
                    }
                    _app.SaveNow();
                    _app.Log.Info("Zapret скачан: " + target + " (версия " + ZapretUpdater.LocalVersion(target) + ")");
                    Render();
                    _status.Text = "Установлено: " + target + " · версия " + ZapretUpdater.LocalVersion(target);
                }));
            }, TaskCreationOptions.LongRunning);
        }

        private void ChooseFolder()
        {
            var dialog = new System.Windows.Forms.FolderBrowserDialog();
            if (dialog.ShowDialog() == System.Windows.Forms.DialogResult.OK)
            {
                _app.Cfg.ZapretDir = dialog.SelectedPath;
                _app.Cfg.Presets.Clear();
                _app.Cfg.Presets.AddRange(_app.Zapret.ScanPresets());
                if (_app.Cfg.Presets.Count > 0 && !_app.Cfg.Presets.Contains(_app.Cfg.Preset))
                {
                    _app.Cfg.Preset = _app.Cfg.Presets.Contains("general.bat") ? "general.bat" : _app.Cfg.Presets[0];
                }
                _app.Save();
                Render();
            }
        }

        private void Render()
        {
            if (_step == 0)
            {
                _title.Text = "Добро пожаловать в «Запрет»";
                _body.Text = "Программа включает обход блокировок DPI (zapret) и умеет поднимать VPN INCY. " +
                    "Мастер займёт полминуты: проверим папку zapret, драйвер и при желании подберём пресет.";
                _status.Text = "Версия " + App.Version + " · " + (_app.Elevated ? "права администратора есть" : "без прав администратора");
            }
            else if (_step == 1)
            {
                _title.Text = "Папка zapret";
                _body.Text = "Укажите папку, где лежат winws2.exe, папка lua и lists. Если она уже настроена, шаг можно пропустить.";
                _status.Text = _app.Zapret.Installed
                    ? "Найдено: " + _app.Zapret.Dir + " · пресетов " + _app.Cfg.Presets.Count
                    : "Папка не настроена или в ней нет winws2.exe";
            }
            else if (_step == 2)
            {
                _title.Text = "Проверка окружения";
                _body.Text = "Обход запускает драйвер WinDivert — для него нужны права администратора. " +
                    "Проверьте строки ниже; если прав нет, запустите программу от имени администратора.";
                _status.Text = "Драйвер WinDivert: " + _app.Zapret.DriverState() +
                    "\nПрава администратора: " + (_app.Elevated ? "есть" : "нет") +
                    "\nСеть: " + NetworkInfo.Name() + " · IPv6: " + _app.Ipv6State();
            }
            else
            {
                _title.Text = "Готово";
                _body.Text = "Можно нажать «Готово»: настройки сохранятся. Подбор пресета запускается кнопкой " +
                    "«Подобрать и включить» на Главной (нужны права администратора).";
                _status.Text = "Пресет: " + (string.IsNullOrEmpty(_app.Cfg.Preset) ? "не выбран" : _app.Cfg.Preset) +
                    "\nTLS: " + TlsSetup.Title(_app.Cfg.TlsMode) +
                    "\nАвтозапуск: " + (ConfigStore.AutostartEnabled() ? "включён" : "выключен");
            }
            _back.Visibility = _step > 0 ? Visibility.Visible : Visibility.Collapsed;
            if (_nextText != null) _nextText.Text = _step >= 3 ? "Готово" : "Далее";
        }

        private void Finish(bool apply)
        {
            if (apply)
            {
                _app.Cfg.WizardDone = true;
                _app.Save();
                _app.Log.Info("Мастер первого запуска завершён");
            }
            else
            {
                _app.Cfg.WizardDone = true;
                _app.Save();
                _app.Log.Info("Мастер первого запуска пропущен");
            }
            Close();
        }
    }
}
