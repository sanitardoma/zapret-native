using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace ZapretNative
{
    /// <summary>Один ZIP для поддержки: конфиг без секретов, журнал, состояние и диагностика.</summary>
    public static class SupportBundle
    {
        public static string Create(App app, out string error)
        {
            error = "";
            string temp = Path.Combine(Path.GetTempPath(), "zapret-report-" + Guid.NewGuid().ToString("N"));
            try
            {
                Directory.CreateDirectory(temp);
                var diagnostics = new StringBuilder();
                diagnostics.AppendLine("Запрет " + App.Version + " · " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
                diagnostics.AppendLine("Windows: " + Environment.OSVersion);
                diagnostics.AppendLine("Права администратора: " + (app.Elevated ? "есть" : "нет"));
                diagnostics.AppendLine("Безопасный режим: " + (app.SafeMode ? "да" : "нет"));
                diagnostics.AppendLine("Режим: " + app.Cfg.Mode + " · сценарий: " + app.Cfg.Scenario);
                diagnostics.AppendLine("Zapret: " + app.Cfg.ZapretDir + " · пресет: " + app.Cfg.Preset);
                diagnostics.AppendLine("Драйвер WinDivert: " + app.Zapret.DriverState());
                diagnostics.AppendLine("Чужие winws: " + app.Zapret.ForeignCount());
                diagnostics.AppendLine("Обход: " + (app.Zapret.Running ? "запущен" : "остановлен"));
                diagnostics.AppendLine("VPN: " + (app.Incy.Running ? "запущен" : "остановлен"));
                diagnostics.AppendLine("Браузерный VPN: " + app.Cfg.BrowserVpnMode);
                diagnostics.AppendLine("Здоровье: " + app.Cfg.LastOkCount + " целей, скорость " + app.Cfg.LastSpeedMbps + " Мбит/с");
                diagnostics.AppendLine("Ошибок в журнале: " + app.Log.Errors + ", предупреждений: " + app.Log.Warnings);
                File.WriteAllText(Path.Combine(temp, "diagnostics.txt"), diagnostics.ToString(), new UTF8Encoding(false));

                try
                {
                    var configPath = app.Store.ConfigPath;
                    if (File.Exists(configPath))
                    {
                        File.WriteAllText(Path.Combine(temp, "config.json"),
                            RedactConfig(File.ReadAllText(configPath)), new UTF8Encoding(false));
                    }
                }
                catch (Exception ex) { error += "config: " + ex.Message + "; "; }

                try
                {
                    if (File.Exists(app.Log.FilePath))
                    {
                        File.Copy(app.Log.FilePath, Path.Combine(temp, "journal.log"), true);
                    }
                }
                catch (Exception ex) { error += "журнал: " + ex.Message + "; "; }

                foreach (var name in new string[] { "winws.log", "tg-ws-proxy.log", "native-error.txt" })
                {
                    try
                    {
                        var source = Path.Combine(app.Store.DataDir, name);
                        if (File.Exists(source)) File.Copy(source, Path.Combine(temp, name), true);
                    }
                    catch { }
                }

                var reports = Path.Combine(app.Store.DataDir, "reports");
                Directory.CreateDirectory(reports);
                var zipPath = Path.Combine(reports, "report-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".zip");
                string output;
                string command = "-NoProfile -Command \"Compress-Archive -Path '" +
                    temp.Replace("'", "''") + "\\*' -DestinationPath '" +
                    zipPath.Replace("'", "''") + "' -Force\"";
                if (!ConfigStore.RunTool("powershell.exe", command, out output))
                {
                    error = "не удалось упаковать: " + (output ?? "").Trim();
                    return null;
                }
                if (!File.Exists(zipPath))
                {
                    error = "архив не создан";
                    return null;
                }
                return zipPath;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return null;
            }
            finally
            {
                try { if (Directory.Exists(temp)) Directory.Delete(temp, true); } catch { }
            }
        }

        /// <summary>Убрать из config.json пароли и резервные копии перед отправкой.</summary>
        public static string RedactConfig(string json)
        {
            try
            {
                var serializer = new JavaScriptSerializer();
                var data = serializer.Deserialize<Dictionary<string, object>>(json);
                if (data == null) return "{}";
                var keys = new List<string>(data.Keys);
                foreach (var key in keys)
                {
                    if (key.IndexOf("Password", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        key.IndexOf("Token", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        key.IndexOf("Secret", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        key.IndexOf("Backup", StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        data[key] = "***";
                    }
                }
                return serializer.Serialize(data);
            }
            catch (Exception ex)
            {
                return "{\"error\": \"" + ex.Message.Replace("\"", "") + "\"}";
            }
        }
    }
}
