using System.Windows.Media;

namespace ZapretNative
{
    /// <summary>Панель цветов одного оформления. Кисти заморожены и общие для всего окна.</summary>
    public sealed class Palette
    {
        public bool Dark;
        public Brush Bg;
        public Brush Sidebar;
        public Brush Card;
        public Brush Raised;
        public Brush Border;
        public Brush BorderStrong;
        public Brush Text;
        public Brush TextDim;
        public Brush TextMute;
        public Brush Green;
        public Brush GreenBg;
        public Brush Blue;
        public Brush BlueBg;
        public Brush Red;
        public Brush RedBg;
        public Brush Amber;
        public Brush AmberBg;
        public Brush Hover;
        public Brush Selected;
        public Brush ChipOn;
        public Brush ChipOff;
        public Brush AccentFg;
        public Brush Track;
    }

    /// <summary>Тёмная и светлая темы; переключение пересобирает интерфейс.</summary>
    public static class Theme
    {
        public static bool Dark = true;
        public static Palette P = Make(true);

        public static void Set(bool dark)
        {
            Dark = dark;
            P = Make(dark);
        }

        private static Brush Solid(uint rgb)
        {
            var brush = new SolidColorBrush(Color.FromRgb((byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb));
            brush.Freeze();
            return brush;
        }

        private static Brush SolidA(byte alpha, uint rgb)
        {
            var brush = new SolidColorBrush(Color.FromArgb(alpha, (byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb));
            brush.Freeze();
            return brush;
        }

        private static Palette Make(bool dark)
        {
            var p = new Palette();
            p.Dark = dark;
            if (dark)
            {
                p.Bg = Solid(0x0D0F13);
                p.Sidebar = Solid(0x11141A);
                p.Card = Solid(0x171B23);
                p.Raised = Solid(0x1C212B);
                p.Border = Solid(0x232A36);
                p.BorderStrong = Solid(0x2E3646);
                p.Text = Solid(0xE9EEF6);
                p.TextDim = Solid(0x9AA7B8);
                p.TextMute = Solid(0x6C7A8D);
                p.Green = Solid(0x3DDC97);
                p.GreenBg = SolidA(0x2A, 0x3DDC97);
                p.Blue = Solid(0x5B9DFF);
                p.BlueBg = SolidA(0x2A, 0x5B9DFF);
                p.Red = Solid(0xFF7A7A);
                p.RedBg = SolidA(0x2A, 0xFF7A7A);
                p.Amber = Solid(0xF5C451);
                p.AmberBg = SolidA(0x26, 0xF5C451);
                p.Hover = Solid(0x1E2430);
                p.Selected = Solid(0x232B3A);
                p.ChipOn = Solid(0x1F3A2E);
                p.ChipOff = Solid(0x1B2029);
                p.AccentFg = Solid(0x0C1310);
                p.Track = Solid(0x2A3242);
            }
            else
            {
                p.Bg = Solid(0xF4F6FA);
                p.Sidebar = Solid(0xFFFFFF);
                p.Card = Solid(0xFFFFFF);
                p.Raised = Solid(0xF0F3F8);
                p.Border = Solid(0xE3E8F0);
                p.BorderStrong = Solid(0xD2D9E4);
                p.Text = Solid(0x101828);
                p.TextDim = Solid(0x57647A);
                p.TextMute = Solid(0x8A97A8);
                p.Green = Solid(0x16A34A);
                p.GreenBg = Solid(0xE6F6EC);
                p.Blue = Solid(0x2563EB);
                p.BlueBg = Solid(0xE8EEFD);
                p.Red = Solid(0xDC2626);
                p.RedBg = Solid(0xFDEBEC);
                p.Amber = Solid(0xB45309);
                p.AmberBg = Solid(0xFDF3E2);
                p.Hover = Solid(0xF2F5FA);
                p.Selected = Solid(0xE9EEF7);
                p.ChipOn = Solid(0xDCF3E6);
                p.ChipOff = Solid(0xE7ECF3);
                p.AccentFg = Solid(0xFFFFFF);
                p.Track = Solid(0xD7DEE9);
            }
            return p;
        }
    }
}
