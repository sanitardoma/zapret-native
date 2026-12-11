using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;

namespace ZapretNative
{
    /// <summary>Мелкий набор элементов интерфейса: карточки, чипы, переключатели, кнопки.</summary>
    public static class Ui
    {
        public static TextBlock T(string text, double size, Brush fg)
        {
            return new TextBlock { Text = Loc.T(text), FontSize = size, Foreground = fg, TextWrapping = TextWrapping.Wrap };
        }

        public static TextBlock H1(string text)
        {
            return new TextBlock { Text = text, FontSize = 24, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text };
        }

        public static TextBlock H2(string text)
        {
            return new TextBlock { Text = text, FontSize = 15, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text };
        }

        public static TextBlock Body(string text)
        {
            return T(text, 13, Theme.P.TextDim);
        }

        public static TextBlock Small(string text)
        {
            return T(text, 11.5, Theme.P.TextMute);
        }

        public static TextBlock Mono(string text)
        {
            var block = T(text, 12, Theme.P.TextDim);
            block.FontFamily = new FontFamily("Consolas");
            return block;
        }

        public static Path Icon(string data, double size, Brush stroke)
        {
            return Icon(data, size, stroke, 1.7);
        }

        public static Path Icon(string data, double size, Brush stroke, double thickness)
        {
            var path = new Path
            {
                Data = Geometry.Parse(data),
                Stroke = stroke,
                StrokeThickness = thickness,
                Stretch = Stretch.Uniform,
                Width = size,
                Height = size,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round,
                Fill = Brushes.Transparent
            };
            return path;
        }

        public static Path IconFill(string data, double size, Brush fill)
        {
            var path = new Path { Data = Geometry.Parse(data), Fill = fill, Stretch = Stretch.Uniform, Width = size, Height = size };
            return path;
        }

        public static Border Card(UIElement child)
        {
            return Card(child, 18);
        }

        public static Border Card(UIElement child, double padding)
        {
            return new Border
            {
                Background = Theme.P.Card,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(14),
                Padding = new Thickness(padding),
                Child = child
            };
        }

        public static StackPanel Row(double gap, params UIElement[] items)
        {
            var panel = new StackPanel { Orientation = Orientation.Horizontal };
            bool first = true;
            foreach (var item in items)
            {
                if (item == null) continue;
                var element = item as FrameworkElement;
                if (!first && element != null)
                {
                    element.Margin = new Thickness(gap, element.Margin.Top, element.Margin.Right, element.Margin.Bottom);
                }
                panel.Children.Add(item);
                first = false;
            }
            return panel;
        }

        public static StackPanel Col(double gap, params UIElement[] items)
        {
            var panel = new StackPanel { Orientation = Orientation.Vertical };
            bool first = true;
            foreach (var item in items)
            {
                if (item == null) continue;
                var element = item as FrameworkElement;
                if (!first && element != null)
                {
                    element.Margin = new Thickness(element.Margin.Left, gap, element.Margin.Right, element.Margin.Bottom);
                }
                panel.Children.Add(item);
                first = false;
            }
            return panel;
        }

        public static FrameworkElement Grow(UIElement child)
        {
            var element = child as FrameworkElement;
            if (element != null) element.HorizontalAlignment = HorizontalAlignment.Stretch;
            return child as FrameworkElement;
        }

        public static Border Spacer()
        {
            return new Border { Background = Brushes.Transparent };
        }

        public static Border Dot(Brush color, double size)
        {
            return new Border
            {
                Width = size,
                Height = size,
                CornerRadius = new CornerRadius(size / 2),
                Background = color,
                VerticalAlignment = VerticalAlignment.Center
            };
        }

        public static Border Divider()
        {
            return new Border { Height = 1, Background = Theme.P.Border, Margin = new Thickness(0, 8, 0, 8) };
        }

        public static Border Chip(string text, bool active, Action click)
        {
            var label = new TextBlock
            {
                Text = Loc.T(text),
                FontSize = 12.5,
                FontWeight = FontWeights.SemiBold,
                Foreground = active ? Theme.P.Green : Theme.P.TextDim
            };
            var chip = new Border
            {
                Background = active ? Theme.P.ChipOn : Theme.P.ChipOff,
                BorderBrush = active ? Theme.P.Green : Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(999),
                Padding = new Thickness(13, 7, 13, 7),
                Child = label,
                Cursor = Cursors.Hand
            };
            chip.MouseEnter += delegate { if (!active) chip.Background = Theme.P.Hover; };
            chip.MouseLeave += delegate { if (!active) chip.Background = Theme.P.ChipOff; };
            chip.MouseLeftButtonUp += delegate
            {
                if (click != null) click();
            };
            return chip;
        }

        public static Border ChipFlat(string text, bool active, Action click)
        {
            return Chip(text, active, click);
        }

        public static Border ButtonP(string text, bool primary, Action click)
        {
            var label = new TextBlock
            {
                Text = text,
                FontSize = 13,
                FontWeight = FontWeights.SemiBold,
                Foreground = primary ? Theme.P.AccentFg : Theme.P.Text
            };
            var button = new Border
            {
                Background = primary ? Theme.P.Green : Theme.P.Raised,
                BorderBrush = primary ? Theme.P.Green : Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(15, 9, 15, 9),
                Child = label,
                Cursor = Cursors.Hand
            };
            Brush normal = primary ? Theme.P.Green : Theme.P.Raised;
            Brush hover = primary ? Theme.P.Green : Theme.P.Hover;
            button.MouseEnter += delegate { button.Background = hover; };
            button.MouseLeave += delegate { button.Background = normal; };
            button.MouseLeftButtonUp += delegate
            {
                if (click != null) click();
            };
            MakeKeyboardButton(button, click);
            return button;
        }

        /// <summary>Клавиатурная доступность кнопки: Tab, Enter/Space и видимая рамка фокуса.</summary>
        public static void MakeKeyboardButton(Border button, Action click)
        {
            if (button == null) return;
            Brush normalBorder = button.BorderBrush;
            button.Focusable = true;
            KeyboardNavigation.SetIsTabStop(button, true);
            button.GotKeyboardFocus += delegate { button.BorderBrush = Theme.P.Green; };
            button.LostKeyboardFocus += delegate { button.BorderBrush = normalBorder; };
            button.KeyDown += delegate (object sender, KeyEventArgs e)
            {
                if (e.Key != Key.Enter && e.Key != Key.Space) return;
                e.Handled = true;
                if (click != null) click();
            };
        }

        public static Border Ghost(string text, Action click)
        {
            var label = new TextBlock { Text = Loc.T(text), FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.TextDim };
            var button = new Border
            {
                Background = Brushes.Transparent,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(12, 7, 12, 7),
                Child = label,
                Cursor = Cursors.Hand
            };
            button.MouseEnter += delegate { button.Background = Theme.P.Hover; };
            button.MouseLeave += delegate { button.Background = Brushes.Transparent; };
            button.MouseLeftButtonUp += delegate
            {
                if (click != null) click();
            };
            MakeKeyboardButton(button, click);
            return button;
        }

        public static Border Link(string text, Action click)
        {
            var label = new TextBlock { Text = Loc.T(text), FontSize = 12.5, Foreground = Theme.P.Blue, Cursor = Cursors.Hand };
            label.MouseLeftButtonUp += delegate
            {
                if (click != null) click();
            };
            return new Border { Child = label, Background = Brushes.Transparent, Cursor = Cursors.Hand };
        }

        public static Border IconButton(string data, string tooltip, Action click)
        {
            var icon = Icon(data, 16, Theme.P.TextDim);
            var button = new Border
            {
                Width = 32,
                Height = 32,
                CornerRadius = new CornerRadius(8),
                Background = Brushes.Transparent,
                Child = icon,
                Cursor = Cursors.Hand,
                ToolTip = tooltip
            };
            icon.HorizontalAlignment = HorizontalAlignment.Center;
            icon.VerticalAlignment = VerticalAlignment.Center;
            icon.Margin = new Thickness(8);
            button.MouseEnter += delegate { button.Background = Theme.P.Hover; };
            button.MouseLeave += delegate { button.Background = Brushes.Transparent; };
            button.MouseLeftButtonUp += delegate
            {
                if (click != null) click();
            };
            MakeKeyboardButton(button, click);
            return button;
        }

        /// <summary>Переключатель: дорожка 42x24 с круглым бегунком.</summary>
        public static Grid Switch(bool on, Action<bool> changed)
        {
            bool state = on;
            var track = new Border
            {
                Width = 42,
                Height = 24,
                CornerRadius = new CornerRadius(12),
                BorderThickness = new Thickness(0),
                Background = state ? Theme.P.Green : Theme.P.Track
            };
            var knob = new Border
            {
                Width = 18,
                Height = 18,
                CornerRadius = new CornerRadius(9),
                Background = Brushes.White,
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(3, 0, 0, 0),
                RenderTransform = new TranslateTransform(state ? 18 : 0, 0)
            };
            var grid = new Grid { Width = 42, Height = 24, Cursor = Cursors.Hand };
            grid.Children.Add(track);
            grid.Children.Add(knob);
            Action toggle = delegate
            {
                state = !state;
                track.Background = state ? Theme.P.Green : Theme.P.Track;
                ((TranslateTransform)knob.RenderTransform).X = state ? 18 : 0;
                if (changed != null) changed(state);
            };
            grid.MouseLeftButtonUp += delegate { toggle(); };
            // Клавиатура: Tab до тумблера, Space/Enter переключают.
            grid.Focusable = true;
            KeyboardNavigation.SetIsTabStop(grid, true);
            grid.GotKeyboardFocus += delegate
            {
                track.BorderThickness = new Thickness(2);
                track.BorderBrush = Theme.P.Green;
            };
            grid.LostKeyboardFocus += delegate { track.BorderThickness = new Thickness(0); };
            grid.KeyDown += delegate (object sender, KeyEventArgs e)
            {
                if (e.Key != Key.Space && e.Key != Key.Enter) return;
                e.Handled = true;
                toggle();
            };
            return grid;
        }

        public static Border Badge(string text, Brush fg, Brush bg)
        {
            return new Border
            {
                Background = bg,
                CornerRadius = new CornerRadius(999),
                Padding = new Thickness(9, 3, 9, 3),
                Child = new TextBlock { Text = text, FontSize = 10.5, FontWeight = FontWeights.SemiBold, Foreground = fg },
                VerticalAlignment = VerticalAlignment.Center
            };
        }

        public static TextBox Input(string text, Action<string> changed, bool multiline, bool password)
        {
            var box = new TextBox
            {
                Text = text == null ? "" : text,
                FontSize = 13,
                Foreground = Theme.P.Text,
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                Padding = new Thickness(10, 8, 10, 8),
                CaretBrush = Theme.P.Text,
                SelectionBrush = Theme.P.Blue,
                AcceptsReturn = multiline,
                TextWrapping = multiline ? TextWrapping.Wrap : TextWrapping.NoWrap,
                MinHeight = multiline ? 96 : 0,
                VerticalScrollBarVisibility = multiline ? ScrollBarVisibility.Auto : ScrollBarVisibility.Disabled
            };
            if (password) box.FontFamily = new FontFamily("Consolas");
            if (changed != null)
            {
                // Сохранение конфига на каждый символ — это запись файла с
                // резервной копией; ждём паузу в наборе и сохраняем один раз.
                var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromMilliseconds(350) };
                timer.Tick += delegate
                {
                    timer.Stop();
                    changed(box.Text);
                };
                box.TextChanged += delegate
                {
                    timer.Stop();
                    timer.Start();
                };
            }
            return box;
        }

        public static ComboBox Select(string[] items, int index, Action<int> changed)
        {
            var box = new ComboBox
            {
                ItemsSource = items,
                SelectedIndex = index < 0 ? 0 : index,
                FontSize = 12.5,
                Padding = new Thickness(8, 5, 8, 5),
                Background = Theme.P.Raised,
                Foreground = Theme.P.Text,
                BorderBrush = Theme.P.Border,
                Height = 34,
                MinWidth = 220
            };
            if (changed != null)
            {
                box.SelectionChanged += delegate
                {
                    if (box.SelectedIndex >= 0) changed(box.SelectedIndex);
                };
            }
            return box;
        }

        public static Border Segment(string[] options, int index, Action<int> changed)
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            var chips = new List<Border>();
            var labels = new List<TextBlock>();
            var holder = new Border
            {
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(11),
                Padding = new Thickness(4),
                HorizontalAlignment = HorizontalAlignment.Left
            };
            for (int i = 0; i < options.Length; i++)
            {
                int selected = i;
                var label = new TextBlock { Text = options[i], FontSize = 12.5, Foreground = Theme.P.TextDim, Margin = new Thickness(10, 4, 10, 4) };
                var chip = new Border { CornerRadius = new CornerRadius(8), Padding = new Thickness(4, 2, 4, 2), Child = label, Cursor = Cursors.Hand };
                if (i == index)
                {
                    chip.Background = Theme.P.Card;
                    label.Foreground = Theme.P.Text;
                }
                chip.MouseLeftButtonUp += delegate
                {
                    for (int j = 0; j < chips.Count; j++)
                    {
                        chips[j].Background = Brushes.Transparent;
                        labels[j].Foreground = Theme.P.TextDim;
                    }
                    chip.Background = Theme.P.Card;
                    label.Foreground = Theme.P.Text;
                    if (changed != null) changed(selected);
                };
                if (i > 0) chip.Margin = new Thickness(4, 0, 0, 0);
                chips.Add(chip);
                labels.Add(label);
                row.Children.Add(chip);
            }
            holder.Child = row;
            return holder;
        }

        public static Border Picker(string[] options, int index, Action<int> changed)
        {
            int current = index < 0 || index >= options.Length ? 0 : index;
            var label = new TextBlock
            {
                Text = options.Length == 0 ? "—" : options[current],
                FontSize = 12.5,
                Foreground = Theme.P.Text,
                MinWidth = 190,
                TextAlignment = TextAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis,
                VerticalAlignment = VerticalAlignment.Center
            };
            var prev = IconButton("M15 6 L9 12 L15 18", "Предыдущий", delegate
            {
                if (options.Length == 0) return;
                current = (current - 1 + options.Length) % options.Length;
                label.Text = options[current];
                if (changed != null) changed(current);
            });
            var next = IconButton("M9 6 L15 12 L9 18", "Следующий", delegate
            {
                if (options.Length == 0) return;
                current = (current + 1) % options.Length;
                label.Text = options[current];
                if (changed != null) changed(current);
            });
            var row = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            row.Children.Add(prev);
            row.Children.Add(label);
            row.Children.Add(next);
            return new Border
            {
                Background = Theme.P.Raised,
                BorderBrush = Theme.P.Border,
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(4, 2, 4, 2),
                Child = row,
                HorizontalAlignment = HorizontalAlignment.Right
            };
        }

        /// <summary>Записать текст только если он изменился: иначе WPF перерисовывает строку каждый тик.</summary>
        public static void SetText(TextBlock block, string value)
        {
            if (block == null) return;
            if (!string.Equals(block.Text, value)) block.Text = value;
        }

        public static void SetForeground(TextBlock block, Brush value)
        {
            if (block == null) return;
            if (!ReferenceEquals(block.Foreground, value)) block.Foreground = value;
        }

        public static void SetVisible(Border border, bool visible)
        {
            if (border == null) return;
            var target = visible ? Visibility.Visible : Visibility.Collapsed;
            if (border.Visibility != target) border.Visibility = target;
        }

        public static void SetBrush(Border border, Brush value)
        {
            if (border == null) return;
            if (!ReferenceEquals(border.Background, value)) border.Background = value;
        }

        public static ScrollViewer Scroll(UIElement content)
        {
            return new ScrollViewer
            {
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                Content = content,
                Padding = new Thickness(0, 0, 8, 0)
            };
        }

        public static Border RowItem(string title, string subtitle, UIElement right)
        {
            var text = new StackPanel();
            text.Children.Add(new TextBlock { Text = Loc.T(title), FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            if (!string.IsNullOrEmpty(subtitle))
            {
                var sub = new TextBlock { Text = Loc.T(subtitle), FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 2, 0, 0), TextWrapping = TextWrapping.Wrap };
                text.Children.Add(sub);
            }
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            grid.Children.Add(text);
            if (right != null)
            {
                Grid.SetColumn(right, 1);
                var element = right as FrameworkElement;
                if (element != null) element.VerticalAlignment = VerticalAlignment.Center;
                grid.Children.Add(right);
            }
            return new Border { Child = grid, Padding = new Thickness(0, 6, 0, 6) };
        }
        public static Border SectionHeader(string title, string hint)
        {
            var stack = new StackPanel();
            stack.Children.Add(new TextBlock { Text = title, FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = Theme.P.Text });
            if (!string.IsNullOrEmpty(hint))
            {
                stack.Children.Add(new TextBlock { Text = hint, FontSize = 11.5, Foreground = Theme.P.TextMute, Margin = new Thickness(0, 3, 0, 0), TextWrapping = TextWrapping.Wrap });
            }
            return new Border { Child = stack, Margin = new Thickness(0, 4, 0, 6) };
        }
    }
}
