using System;
using System.IO;
using System.Net.Http;
using System.Text;
using System.Web.Script.Serialization;

namespace ZapretNative
{
    /// <summary>Манифест обновления программы: версия, ссылка и SHA-256.</summary>
    public sealed class UpdateManifest
    {
        public string Version { get; set; }
        public string Url { get; set; }
        public string Sha256 { get; set; }
        public string Notes { get; set; }
    }

    /// <summary>
    /// Автообновление программы по манифесту: JSON с полями version, url, sha256.
    /// Скачивание идёт в папку update, хеш проверяется, установка — через Updater
    /// (с уже готовым откатом на предыдущую версию).
    /// </summary>
    public static class AppUpdater
    {
        public static UpdateManifest Fetch(string manifestUrl, out string error)
        {
            error = "";
            try
            {
                if (string.IsNullOrEmpty(manifestUrl)) { error = "не задан адрес манифеста"; return null; }
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromSeconds(20);
                    client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ZapretNative/" + App.Version);
                    var json = client.GetStringAsync(manifestUrl).GetAwaiter().GetResult();
                    var manifest = new JavaScriptSerializer().Deserialize<UpdateManifest>(json);
                    if (manifest == null || string.IsNullOrEmpty(manifest.Version) || string.IsNullOrEmpty(manifest.Url))
                    {
                        error = "манифест без version/url";
                        return null;
                    }
                    return manifest;
                }
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return null;
            }
        }

        /// <summary>Есть ли версия новее текущей.</summary>
        public static bool IsNewer(UpdateManifest manifest)
        {
            return manifest != null && Updater.Compare(manifest.Version, App.Version) > 0;
        }

        /// <summary>Скачать файл в папку update и проверить SHA-256.</summary>
        public static bool Download(UpdateManifest manifest, out string error)
        {
            error = "";
            var temp = Path.Combine(Updater.UpdateDir, "ZapretNative.exe.download");
            try
            {
                Directory.CreateDirectory(Updater.UpdateDir);
                using (var client = new HttpClient())
                {
                    client.Timeout = TimeSpan.FromMinutes(5);
                    client.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ZapretNative/" + App.Version);
                    using (var response = client.GetAsync(manifest.Url, HttpCompletionOption.ResponseHeadersRead).GetAwaiter().GetResult())
                    {
                        if (!response.IsSuccessStatusCode)
                        {
                            error = "сервер ответил " + (int)response.StatusCode;
                            return false;
                        }
                        using (var input = response.Content.ReadAsStreamAsync().GetAwaiter().GetResult())
                        using (var output = File.Create(temp))
                        {
                            input.CopyTo(output);
                        }
                    }
                }
                if (!HashUtil.Matches(temp, manifest.Sha256))
                {
                    error = "SHA-256 не совпал — файл не установлен";
                    try { File.Delete(temp); } catch { }
                    return false;
                }
                if (File.Exists(Updater.UpdateExe)) File.Delete(Updater.UpdateExe);
                File.Move(temp, Updater.UpdateExe);
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                try { if (File.Exists(temp)) File.Delete(temp); } catch { }
                return false;
            }
        }
    }
}
