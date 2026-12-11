using System;
using System.Collections.Generic;
using System.Globalization;

namespace ZapretNative
{
    /// <summary>Суточный срез здоровья: доступность целей, скорость, перезапуски и ошибки.</summary>
    public sealed class HealthDay
    {
        public string Date { get; set; }
        public int Ok { get; set; }
        public int Total { get; set; }
        public double Speed { get; set; }
        public int Restarts { get; set; }
        public int Errors { get; set; }
    }

    public static class HealthHistory
    {
        private const int Limit = 30;

        public static void Record(App app)
        {
            try
            {
                var days = app.Cfg.HealthDays;
                if (days == null)
                {
                    days = new List<HealthDay>();
                    app.Cfg.HealthDays = days;
                }
                string today = DateTime.Now.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
                HealthDay day = null;
                foreach (var item in days) if (item.Date == today) { day = item; break; }
                if (day == null)
                {
                    day = new HealthDay { Date = today };
                    days.Insert(0, day);
                }
                day.Ok = (int)Math.Round((double)app.Cfg.LastOkCount);
                try { day.Total = CheckEngine.WithEssentials(app.Cfg.Targets).Count; }
                catch { if (day.Total <= 0) day.Total = day.Ok; }
                day.Speed = app.Cfg.LastSpeedMbps;
                day.Restarts = app.Restarts;
                day.Errors = app.Log.Errors;
                while (days.Count > Limit) days.RemoveAt(days.Count - 1);
            }
            catch
            {
            }
        }

        /// <summary>Короткая строка «11.12: 3/4 · 28 Мбит/с» для Главной.</summary>
        public static string Summary(App app)
        {
            var days = app.Cfg.HealthDays;
            if (days == null || days.Count == 0) return "ещё нет данных";
            var parts = new List<string>();
            for (int i = 0; i < days.Count && i < 5; i++)
            {
                var day = days[i];
                string date = day.Date;
                if (date != null && date.Length >= 10) date = date.Substring(8, 2) + "." + date.Substring(5, 2);
                parts.Add(date + ": " + day.Ok + "/" + (day.Total > 0 ? day.Total : 4) +
                          (day.Speed > 0 ? " · " + day.Speed.ToString("0") + " Мбит/с" : ""));
            }
            return string.Join(" · ", parts);
        }
    }
}
