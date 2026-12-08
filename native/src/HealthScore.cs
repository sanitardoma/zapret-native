using System;

namespace ZapretNative
{
    /// <summary>
    /// Одна цифра «как дела»: успешность целей, скорость, пинг и стабильность
    /// последнего пресета. Считается по уже собранным данным, без сети.
    /// </summary>
    public static class HealthScore
    {
        public static int Compute(int okCount, int total, double mbps, int ping, double stability)
        {
            if (total <= 0) return 0;
            var success = Clamp((double)okCount / total);
            var speed = Clamp(mbps / 200.0);
            var pingPart = ping <= 0 ? 0 : Clamp(1.0 - ping / 1200.0);
            var stabilityPart = Clamp(stability);
            var score = success * 60 + speed * 20 + pingPart * 10 + stabilityPart * 10;
            return (int)Math.Round(Clamp(score / 100.0) * 100);
        }

        public static string Label(int score)
        {
            if (score >= 80) return "отлично";
            if (score >= 60) return "хорошо";
            if (score >= 40) return "средне";
            return "плохо";
        }

        public static string Breakdown(int okCount, int total, double mbps, int ping, double stability)
        {
            return "цели " + okCount + "/" + total +
                " · скорость " + mbps.ToString("0.0") + " Мбит/с" +
                " · пинг " + ping + " мс" +
                " · стабильность " + (int)Math.Round(Clamp(stability) * 100) + "%";
        }

        private static double Clamp(double value)
        {
            if (value < 0) return 0;
            if (value > 1) return 1;
            return value;
        }
    }
}
