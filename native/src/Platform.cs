using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace ZapretNative
{
    /// <summary>
    /// Сеть: имя активного подключения, IPv6 и состояние DoH. Все медленные
    /// проверки (PowerShell) кэшируются и выполняются в фоне: экран настроек
    /// не должен замирать на две-три секунды.
    /// </summary>
    public static class NetworkInfo
    {
        private static string _name = "";
        private static DateTime _nameAt = DateTime.MinValue;
        private static DateTime _nameAttemptAt = DateTime.MinValue;
        private static volatile bool _nameProbing;

        private static string _adapter = "";
        private static DateTime _adapterAt = DateTime.MinValue;
        private static volatile bool _adapterProbing;

        private static bool? _ipv6;
        private static DateTime _ipv6At = DateTime.MinValue;
        private static volatile bool _ipv6Probing;

        static NetworkInfo()
        {
            try
            {
                // Смена адреса/подключения — событие, а не опрос: PowerShell
                // (Get-NetRoute) запускается только при реальном изменении.
                System.Net.NetworkInformation.NetworkChange.NetworkAddressChanged += delegate
                {
                    Invalidate();
                    Prime();
                };
                System.Net.NetworkInformation.NetworkChange.NetworkAvailabilityChanged += delegate
                {
                    Invalidate();
                    Prime();
                };
            }
            catch
            {
            }
        }

        /// <summary>Имя сети (SSID, если есть права, иначе имя подключения).</summary>
        public static string Name()
        {
            if (!string.IsNullOrEmpty(_name) && (DateTime.Now - _nameAt).TotalSeconds < 600) return _name;
            Prime();
            return string.IsNullOrEmpty(_name) ? "сеть" : _name;
        }

        /// <summary>Определить имя сети в фоне; при неудаче — не чаще раза в минуту.</summary>
        public static void Prime()
        {
            if (_nameProbing) return;
            if (_nameAttemptAt != DateTime.MinValue && (DateTime.Now - _nameAttemptAt).TotalSeconds < 60) return;
            _nameAttemptAt = DateTime.Now;
            _nameProbing = true;
            Task.Run(delegate
            {
                try
                {
                    var name = WifiSsid();
                    if (string.IsNullOrEmpty(name)) name = AdapterNameSync();
                    if (string.IsNullOrEmpty(name)) name = ConnectedInterface();
                    if (!string.IsNullOrEmpty(name))
                    {
                        _name = name;
                        _nameAt = DateTime.Now;
                    }
                }
                finally
                {
                    _nameProbing = false;
                }
            });
        }

        /// <summary>Имя адаптера с маршрутом по умолчанию (кэш 15 минут, обновление в фоне).</summary>
        public static string AdapterName
        {
            get
            {
                if (!string.IsNullOrEmpty(_adapter) && (DateTime.Now - _adapterAt).TotalSeconds < 900) return _adapter;
                ProbeAdapter();
                return _adapter;
            }
        }

        public static void ProbeAdapter()
        {
            if (_adapterProbing) return;
            _adapterProbing = true;
            Task.Run(delegate
            {
                try
                {
                    var name = AdapterNameSync();
                    if (!string.IsNullOrEmpty(name))
                    {
                        _adapter = name;
                        _adapterAt = DateTime.Now;
                        _ipv6 = null;
                    }
                }
                finally
                {
                    _adapterProbing = false;
                }
            });
        }

        /// <summary>Совместимость: имя адаптера по умолчанию.</summary>
        public static string DefaultAdapter()
        {
            return AdapterName;
        }

        /// <summary>Состояние привязки IPv6 на адаптере с кэшем 5 минут.</summary>
        public static bool? Ipv6BoundCached(string adapter)
        {
            if (_ipv6.HasValue && (DateTime.Now - _ipv6At).TotalSeconds < 300) return _ipv6;
            if (!string.IsNullOrEmpty(adapter) && !_ipv6Probing)
            {
                _ipv6Probing = true;
                Task.Run(delegate
                {
                    try
                    {
                        _ipv6 = Ipv6Bound(adapter);
                        _ipv6At = DateTime.Now;
                    }
                    finally
                    {
                        _ipv6Probing = false;
                    }
                });
            }
            return _ipv6;
        }

        public static void Invalidate()
        {
            _nameAt = DateTime.MinValue;
            _nameAttemptAt = DateTime.MinValue;
            _adapterAt = DateTime.MinValue;
            _ipv6 = null;
            _ipv6At = DateTime.MinValue;
            _fingerprint = null;
            _fingerprintAt = DateTime.MinValue;
        }

        private static string WifiSsid()
        {
            string output;
            if (!ConfigStore.RunTool("netsh.exe", "wlan show interfaces", out output)) return "";
            foreach (var line in output.Split('\n'))
            {
                var text = line.Trim();
                int colon = text.IndexOf(':');
                if (colon <= 0) continue;
                var key = text.Substring(0, colon).Trim();
                if (key.Equals("SSID", StringComparison.OrdinalIgnoreCase) ||
                    key.Equals("Имя SSID", StringComparison.OrdinalIgnoreCase) ||
                    key.Equals("SSID name", StringComparison.OrdinalIgnoreCase))
                {
                    var value = text.Substring(colon + 1).Trim();
                    if (value.Length > 0) return value;
                }
            }
            return "";
        }

        private static string ConnectedInterface()
        {
            string output;
            if (!ConfigStore.RunTool("netsh.exe", "interface show interface", out output)) return "";
            foreach (var line in output.Split('\n'))
            {
                var text = line.Trim();
                if (text.Length == 0) continue;
                bool connected = text.IndexOf("Connected", StringComparison.OrdinalIgnoreCase) >= 0 ||
                    text.IndexOf("Подключен", StringComparison.OrdinalIgnoreCase) >= 0;
                if (!connected) continue;
                int index = text.LastIndexOf("  ", StringComparison.Ordinal);
                if (index > 0) return text.Substring(index).Trim();
            }
            return "";
        }

        private static string AdapterNameSync()
        {
            try
            {
                var ps = new ProcessStartInfo
                {
                    FileName = "powershell.exe",
                    Arguments = "-NoProfile -Command \"(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | Select-Object -First 1).InterfaceAlias\"",
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true
                };
                using (var process = Process.Start(ps))
                {
                    if (process == null) return "";
                    var outTask = process.StandardOutput.ReadToEndAsync();
                    process.StandardError.ReadToEndAsync();
                    if (!process.WaitForExit(8000))
                    {
                        try { process.Kill(); } catch { }
                        return "";
                    }
                    return outTask.Result.Trim();
                }
            }
            catch
            {
                return "";
            }
        }

        /// <summary>Включена ли привязка IPv6 на адаптере (блокирующая проверка).</summary>
        public static bool Ipv6Bound(string adapter)
        {
            if (string.IsNullOrEmpty(adapter)) return false;
            try
            {
                var ps = new ProcessStartInfo
                {
                    FileName = "powershell.exe",
                    Arguments = "-NoProfile -Command \"(Get-NetAdapterBinding -Name '" + adapter.Replace("'", "''") + "' -ComponentID ms_tcpip6 -ErrorAction SilentlyContinue).Enabled\"",
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true
                };
                using (var process = Process.Start(ps))
                {
                    if (process == null) return false;
                    var outTask = process.StandardOutput.ReadToEndAsync();
                    process.StandardError.ReadToEndAsync();
                    if (!process.WaitForExit(8000))
                    {
                        try { process.Kill(); } catch { }
                        return false;
                    }
                    return string.Equals(outTask.Result.Trim(), "True", StringComparison.OrdinalIgnoreCase);
                }
            }
            catch
            {
                return false;
            }
        }

        /// <summary>Включить или выключить IPv6 на адаптере (нужны права).</summary>
        public static bool SetIpv6(string adapter, bool enabled, out string error)
        {
            error = "";
            if (string.IsNullOrEmpty(adapter))
            {
                error = "не определён активный адаптер";
                return false;
            }
            var name = adapter.Replace("'", "''");
            var command = enabled
                ? "Enable-NetAdapterBinding -Name '" + name + "' -ComponentID ms_tcpip6"
                : "Disable-NetAdapterBinding -Name '" + name + "' -ComponentID ms_tcpip6";
            string output;
            if (ConfigStore.RunTool("powershell.exe", "-NoProfile -Command \"" + command + "\"", out output))
            {
                _ipv6 = enabled;
                _ipv6At = DateTime.Now;
                return true;
            }
            error = output.Trim();
            if (error.Length > 160) error = error.Substring(0, 160);
            return false;
        }

        /// <summary>Максимальный размер пакета без фрагментации (MTU) до 1.1.1.1.</summary>
        public static int MeasureMtu(out string detail)
        {
            detail = "";
            int low = 1200;
            int high = 1472;
            int best = 0;
            for (int size = high; size >= low; size -= 20)
            {
                string output;
                var args = "-n 1 -f -l " + size + " -w 1200 1.1.1.1";
                if (!ConfigStore.RunTool("ping.exe", args, out output)) continue;
                if (output.IndexOf("TTL", StringComparison.OrdinalIgnoreCase) >= 0 ||
                    output.IndexOf("ttl=", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    best = size;
                    break;
                }
            }
            if (best == 0)
            {
                detail = "не удалось определить (ICMP может быть закрыт)";
                return 0;
            }
            detail = "MTU ≈ " + (best + 28) + " байт (пакет " + best + " без фрагментации)";
            return best + 28;
        }

        /// <summary>Включить или выключить DNS over HTTPS (Windows 11).</summary>
        public static bool SetDoh(bool enabled, out string error)
        {
            error = "";
            string output;
            if (enabled)
            {
                ConfigStore.RunTool("netsh.exe", "dns delete encryption server=1.1.1.1", out output);
                ConfigStore.RunTool("netsh.exe", "dns add encryption server=1.1.1.1 dohtemplate=https://cloudflare-dns.com/dns-query autoupgrade=yes", out output);
                if (!ConfigStore.RunTool("netsh.exe", "dns set global doh=yes", out output))
                {
                    error = string.IsNullOrEmpty(output.Trim()) ? "команда DoH не выполнена" : output.Trim();
                    return false;
                }
            }
            else
            {
                if (!ConfigStore.RunTool("netsh.exe", "dns set global doh=no", out output))
                {
                    error = string.IsNullOrEmpty(output.Trim()) ? "команда DoH не выполнена" : output.Trim();
                    return false;
                }
            }
            return true;
        }

        /// <summary>Настроен ли DNS over HTTPS (Windows 11): "включён", "выключен", "не поддерживается".</summary>
        private static string _doh;
        private static DateTime _dohAt = DateTime.MinValue;

        /// <summary>
        /// Состояние DoH из кэша: netsh запускается в фоне, а не при построении UI.
        /// </summary>
        public static string DohState()
        {
            if (_doh == null)
            {
                Task.Factory.StartNew(delegate { DohStateFresh(); }, TaskScheduler.Default);
                return "проверяется…";
            }
            if ((DateTime.Now - _dohAt).TotalSeconds > 120)
            {
                Task.Factory.StartNew(delegate { DohStateFresh(); }, TaskScheduler.Default);
            }
            return _doh;
        }

        /// <summary>Опросить netsh заново и обновить кэш.</summary>
        public static string DohStateFresh()
        {
            string value = ProbeDoh();
            _doh = value;
            _dohAt = DateTime.Now;
            return value;
        }

        /// <summary>Прогреть кэш в фоне при старте.</summary>
        public static void PrimeDoh()
        {
            Task.Factory.StartNew(delegate { DohStateFresh(); }, TaskScheduler.Default);
        }

        private static string ProbeDoh()
        {
            string output;
            if (ConfigStore.RunTool("netsh.exe", "dns show global", out output))
            {
                if (output.IndexOf("DoH", StringComparison.OrdinalIgnoreCase) >= 0 || output.IndexOf("шифрован", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    bool enabled = output.IndexOf("yes", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        output.IndexOf("да", StringComparison.OrdinalIgnoreCase) >= 0;
                    return enabled ? "включён" : "выключен";
                }
            }
            return "не поддерживается системой";
        }

        private static string _fingerprint;
        private static DateTime _fingerprintAt = DateTime.MinValue;
        private static bool _fingerprintProbing;

        /// <summary>
        /// Отпечаток сети: OUI шлюза, подсеть, DNS и MTU. Не зависит от имени сети,
        /// поэтому переименование Wi-Fi или смена точки доступа не сбрасывает пресет.
        /// </summary>
        public static string Fingerprint()
        {
            if (!string.IsNullOrEmpty(_fingerprint) && (DateTime.Now - _fingerprintAt).TotalSeconds < 300) return _fingerprint;
            PrimeFingerprint();
            return _fingerprint ?? "";
        }

        /// <summary>Отпечаток без ожидания: пусто, пока не посчитан в фоне.</summary>
        public static string FingerprintCached()
        {
            return _fingerprint ?? "";
        }

        public static void PrimeFingerprint()
        {
            if (_fingerprintProbing) return;
            _fingerprintProbing = true;
            Task.Run(delegate
            {
                try
                {
                    var value = ComputeFingerprint();
                    if (!string.IsNullOrEmpty(value))
                    {
                        _fingerprint = value;
                        _fingerprintAt = DateTime.Now;
                    }
                }
                catch
                {
                }
                finally
                {
                    _fingerprintProbing = false;
                }
            });
        }

        private static string ComputeFingerprint()
        {
            foreach (var adapter in System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces())
            {
                if (adapter.OperationalStatus != System.Net.NetworkInformation.OperationalStatus.Up) continue;
                if (adapter.NetworkInterfaceType == System.Net.NetworkInformation.NetworkInterfaceType.Loopback) continue;
                var properties = adapter.GetIPProperties();
                System.Net.IPAddress gateway = null;
                foreach (var item in properties.GatewayAddresses)
                {
                    if (item.Address.AddressFamily == System.Net.Sockets.AddressFamily.InterNetwork)
                    {
                        gateway = item.Address;
                        break;
                    }
                }
                if (gateway == null) continue;
                System.Net.IPAddress local = null;
                foreach (var item in properties.UnicastAddresses)
                {
                    if (item.Address.AddressFamily == System.Net.Sockets.AddressFamily.InterNetwork)
                    {
                        local = item.Address;
                        break;
                    }
                }
                if (local == null) continue;
                var dns = "";
                foreach (var item in properties.DnsAddresses)
                {
                    if (item.AddressFamily == System.Net.Sockets.AddressFamily.InterNetwork)
                    {
                        dns = item.ToString();
                        break;
                    }
                }
                var mtu = 1500;
                try
                {
                    var ipv4 = properties.GetIPv4Properties();
                    if (ipv4 != null) mtu = ipv4.Mtu;
                }
                catch
                {
                }
                var octets = local.ToString().Split('.');
                var subnet = octets.Length == 4 ? octets[0] + "." + octets[1] + "." + octets[2] : local.ToString();
                var mac = GatewayMac(gateway.ToString());
                var oui = mac.Length >= 8 ? mac.Substring(0, 8) : mac;
                return (oui + "|" + subnet + "|" + dns + "|" + mtu).ToLowerInvariant();
            }
            return "";
        }

        private static string GatewayMac(string gateway)
        {
            try
            {
                var info = new ProcessStartInfo("arp.exe", "-a " + gateway)
                {
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true
                };
                using (var process = Process.Start(info))
                {
                    if (process == null) return "";
                    var text = process.StandardOutput.ReadToEnd();
                    process.WaitForExit(2000);
                    var match = System.Text.RegularExpressions.Regex.Match(text, "([0-9a-fA-F]{2}[-:]){5}[0-9a-fA-F]{2}");
                    if (match.Success) return match.Value.Replace(':', '-').ToLowerInvariant();
                }
            }
            catch
            {
            }
            return "";
        }
    }

    /// <summary>Состояние INCY, которое видно снаружи: режим туннеля из его настроек.</summary>
    public static class IncyInfo
    {
        public static string TunnelMode()
        {
            try
            {
                var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "INCY", "preferences.json");
                if (!File.Exists(path)) return "неизвестно";
                var text = File.ReadAllText(path, Encoding.UTF8);
                var match = System.Text.RegularExpressions.Regex.Match(text, "\"tunnelMode\"\\s*:\\s*\"([^\"]+)\"");
                if (match.Success) return match.Groups[1].Value;
                return "неизвестно";
            }
            catch
            {
                return "неизвестно";
            }
        }

        public static string TunnelText()
        {
            var mode = TunnelMode();
            if (mode.IndexOf("TUN", StringComparison.OrdinalIgnoreCase) >= 0) return "TUN включён";
            if (mode.IndexOf("SYSTEM_PROXY", StringComparison.OrdinalIgnoreCase) >= 0) return "SYSTEM_PROXY (только прокси)";
            return mode;
        }
    }

    /// <summary>Глобальные горячие клавиши окна.</summary>
    public static class Hotkeys
    {
        public const int ModAlt = 0x0001;
        public const int ModControl = 0x0002;
        public const int ModShift = 0x0004;
        public const int ModWin = 0x0008;

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool RegisterHotKey(IntPtr window, int id, int modifiers, int key);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool UnregisterHotKey(IntPtr window, int id);

        public static bool Register(IntPtr window, int id, int modifiers, int key)
        {
            try
            {
                return RegisterHotKey(window, id, modifiers, key);
            }
            catch
            {
                return false;
            }
        }

        public static void Unregister(IntPtr window, int id)
        {
            try
            {
                UnregisterHotKey(window, id);
            }
            catch
            {
            }
        }

        /// <summary>Буква латиницей → виртуальный код клавиши.</summary>
        public static int KeyFromLetter(string letter, int fallback)
        {
            if (string.IsNullOrEmpty(letter) || letter.Length != 1) return fallback;
            char value = char.ToUpperInvariant(letter[0]);
            if (value < 'A' || value > 'Z') return fallback;
            return 0x41 + (value - 'A');
        }
    }

    /// <summary>
    /// HTTP-прокси для телефона: CONNECT и обычные запросы. Требует логин и
    /// пароль, по умолчанию слушает только 127.0.0.1 — открытый прокси в
    /// локальной сети был бы дырой в безопасности.
    /// </summary>
    public sealed class LanProxy
    {
        private readonly AppConfig _cfg;
        private readonly Journal _log;
        private readonly SemaphoreSlim _limit = new SemaphoreSlim(32);
        private System.Net.Sockets.TcpListener _listener;
        private volatile bool _running;

        public LanProxy(AppConfig cfg, Journal log)
        {
            _cfg = cfg;
            _log = log;
        }

        public bool Running
        {
            get { return _running; }
        }

        public int Port
        {
            get { return _cfg.LanProxyPort <= 0 ? 10809 : _cfg.LanProxyPort; }
        }

        /// <summary>Пароль из защищённого хранилища (или старый открытый, если остался).</summary>
        public string Password
        {
            get
            {
                var stored = Secrets.Unprotect(_cfg.LanProxyPasswordEnc);
                if (!string.IsNullOrEmpty(stored)) return stored;
                return _cfg.LanProxyPassword ?? "";
            }
        }

        /// <summary>Создать пароль, если его ещё нет: без пароля прокси не запускается.</summary>
        public string EnsurePassword()
        {
            var password = Password;
            if (!string.IsNullOrEmpty(password)) return password;
            password = Secrets.GeneratePassword(12);
            _cfg.LanProxyPasswordEnc = Secrets.Protect(password);
            _cfg.LanProxyPassword = "";
            return password;
        }

        /// <summary>Прокси доступен только с этого компьютера, если не разрешена локальная сеть.</summary>
        public bool LocalOnly
        {
            get { return !_cfg.LanProxyAllowLan; }
        }

        public string BindText
        {
            get { return LocalOnly ? "только этот компьютер" : "локальная сеть"; }
        }

        public string Address
        {
            get { return "http://" + (LocalOnly ? "127.0.0.1" : LocalIp()) + ":" + Port; }
        }

        public static string LocalIp()
        {
            try
            {
                foreach (var address in System.Net.Dns.GetHostAddresses(System.Net.Dns.GetHostName()))
                {
                    if (address.AddressFamily == System.Net.Sockets.AddressFamily.InterNetwork &&
                        !System.Net.IPAddress.IsLoopback(address)) return address.ToString();
                }
            }
            catch
            {
            }
            return "127.0.0.1";
        }

        public bool Start(out string error)
        {
            error = "";
            if (_running) return true;
            if (string.IsNullOrEmpty(Password))
            {
                error = "не задан пароль — прокси не запущен";
                return false;
            }
            try
            {
                var bind = LocalOnly ? System.Net.IPAddress.Loopback : System.Net.IPAddress.Any;
                _listener = new System.Net.Sockets.TcpListener(bind, Port);
                _listener.Start();
                _running = true;
                var thread = new Thread(AcceptLoop) { IsBackground = true };
                thread.Start();
                _log.Info("LAN-прокси запущен: " + Address + " (" + BindText + ")");
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                _log.Error("LAN-прокси не запущен: " + ex.Message);
                return false;
            }
        }

        public void Stop()
        {
            _running = false;
            try
            {
                if (_listener != null) _listener.Stop();
            }
            catch
            {
            }
            _listener = null;
            _log.Info("LAN-прокси остановлен");
        }

        private void AcceptLoop()
        {
            while (_running)
            {
                System.Net.Sockets.TcpClient client = null;
                try
                {
                    client = _listener.AcceptTcpClient();
                }
                catch
                {
                    break;
                }
                if (!_limit.Wait(0))
                {
                    try { client.Close(); } catch { }
                    continue;
                }
                var worker = new Thread(delegate (object state)
                {
                    try { Handle((System.Net.Sockets.TcpClient)state); }
                    finally { _limit.Release(); }
                }) { IsBackground = true };
                worker.Start(client);
            }
        }

        private void Handle(System.Net.Sockets.TcpClient client)
        {
            try
            {
                client.ReceiveTimeout = 15000;
                client.SendTimeout = 15000;
                using (client)
                using (var stream = client.GetStream())
                {
                    var header = ReadHeader(stream);
                    if (header == null) return;
                    var lines = header.Split('\n');
                    if (lines.Length == 0) return;
                    var first = lines[0].Trim();
                    var parts = first.Split(' ');
                    if (parts.Length < 3) return;
                    var method = parts[0].ToUpperInvariant();
                    var target = parts[1];
                    if (!CheckAuth(lines))
                    {
                        Write(stream, "HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"zapret\"\r\nContent-Length: 0\r\n\r\n");
                        return;
                    }
                    if (method == "CONNECT")
                    {
                        var hostPort = target.Split(':');
                        if (hostPort.Length != 2) return;
                        int port;
                        if (!int.TryParse(hostPort[1], out port) || port <= 0 || port > 65535) return;
                        using (var remote = new System.Net.Sockets.TcpClient())
                        {
                            var connect = remote.ConnectAsync(hostPort[0], port);
                            if (!connect.Wait(10000)) return;
                            Write(stream, "HTTP/1.1 200 Connection Established\r\n\r\n");
                            var remoteStream = remote.GetStream();
                            var t1 = Task.Run(delegate { Copy(stream, remoteStream); });
                            var t2 = Task.Run(delegate { Copy(remoteStream, stream); });
                            Task.WaitAny(new[] { t1, t2 }, 60000);
                        }
                        return;
                    }
                    var uri = new Uri(target.StartsWith("http", StringComparison.OrdinalIgnoreCase) ? target : "http://" + HostOf(lines) + target);
                    using (var remote = new System.Net.Sockets.TcpClient())
                    {
                        if (!remote.ConnectAsync(uri.Host, uri.Port).Wait(10000)) return;
                        var remoteStream = remote.GetStream();
                        var request = BuildRequest(header, method, uri);
                        var bytes = Encoding.ASCII.GetBytes(request);
                        remoteStream.Write(bytes, 0, bytes.Length);
                        Copy(remoteStream, stream);
                    }
                }
            }
            catch
            {
            }
        }

        private bool CheckAuth(string[] lines)
        {
            // Без логина и пароля прокси не пускает никого: иначе это открытый прокси.
            var password = Password;
            var expected = (_cfg.LanProxyUser ?? "") + ":" + password;
            if (string.IsNullOrEmpty(_cfg.LanProxyUser) || string.IsNullOrEmpty(password)) return false;
            foreach (var line in lines)
            {
                var text = line.Trim();
                if (!text.StartsWith("Proxy-Authorization:", StringComparison.OrdinalIgnoreCase)) continue;
                var value = text.Substring(text.IndexOf(':') + 1).Trim();
                if (!value.StartsWith("Basic ", StringComparison.OrdinalIgnoreCase)) continue;
                try
                {
                    var decoded = Encoding.UTF8.GetString(Convert.FromBase64String(value.Substring(6).Trim()));
                    return Secrets.FixedTimeEquals(decoded, expected);
                }
                catch
                {
                    return false;
                }
            }
            return false;
        }

        private static string HostOf(string[] lines)
        {
            foreach (var line in lines)
            {
                var text = line.Trim();
                if (text.StartsWith("Host:", StringComparison.OrdinalIgnoreCase)) return text.Substring(5).Trim();
            }
            return "";
        }

        private static string BuildRequest(string header, string method, Uri uri)
        {
            var lines = header.Replace("\r", "").Split('\n');
            var builder = new StringBuilder();
            builder.Append(method).Append(' ').Append(uri.PathAndQuery).Append(" HTTP/1.1\r\n");
            for (int i = 1; i < lines.Length; i++)
            {
                var text = lines[i];
                if (text.Length == 0) continue;
                if (text.StartsWith("Proxy-", StringComparison.OrdinalIgnoreCase)) continue;
                if (text.StartsWith("Connection:", StringComparison.OrdinalIgnoreCase)) continue;
                builder.Append(text).Append("\r\n");
            }
            builder.Append("Connection: close\r\n\r\n");
            return builder.ToString();
        }

        private static string ReadHeader(System.Net.Sockets.NetworkStream stream)
        {
            var builder = new StringBuilder();
            var buffer = new byte[1];
            while (builder.Length < 16384)
            {
                int read;
                try { read = stream.Read(buffer, 0, 1); }
                catch { return null; }
                if (read <= 0) break;
                builder.Append((char)buffer[0]);
                if (builder.Length >= 4 && builder.ToString(builder.Length - 4, 4) == "\r\n\r\n") break;
            }
            return builder.Length == 0 ? null : builder.ToString();
        }

        private static void Write(System.Net.Sockets.NetworkStream stream, string text)
        {
            var bytes = Encoding.ASCII.GetBytes(text);
            stream.Write(bytes, 0, bytes.Length);
        }

        private static void Copy(Stream from, Stream to)
        {
            try
            {
                var buffer = new byte[32 * 1024];
                while (true)
                {
                    int read = from.Read(buffer, 0, buffer.Length);
                    if (read <= 0) break;
                    to.Write(buffer, 0, read);
                }
            }
            catch
            {
            }
        }
    }

    /// <summary>Проверки утечек: какие DNS-серверы используются и есть ли глобальный IPv6.</summary>
    public static class LeakCheck
    {
        /// <summary>DNS-серверы активных адаптеров (без внешних процессов).</summary>
        public static string[] DnsServers()
        {
            var result = new List<string>();
            try
            {
                foreach (var adapter in NetworkInterface.GetAllNetworkInterfaces())
                {
                    if (adapter.OperationalStatus != OperationalStatus.Up) continue;
                    if (adapter.NetworkInterfaceType == NetworkInterfaceType.Loopback) continue;
                    try
                    {
                        foreach (var dns in adapter.GetIPProperties().DnsAddresses)
                        {
                            var text = dns.ToString();
                            // link-local (fe80::) — служебный адрес адаптера, не утечка к провайдеру.
                            if (text.StartsWith("fe80", StringComparison.OrdinalIgnoreCase)) continue;
                            if (!result.Contains(text)) result.Add(text);
                        }
                    }
                    catch { }
                }
            }
            catch { }
            return result.ToArray();
        }

        /// <summary>Глобальные IPv6-адреса: они не идут через SOCKS-прокси и могут утекать.</summary>
        public static string[] GlobalIpv6()
        {
            var result = new List<string>();
            try
            {
                foreach (var adapter in NetworkInterface.GetAllNetworkInterfaces())
                {
                    if (adapter.OperationalStatus != OperationalStatus.Up) continue;
                    if (adapter.NetworkInterfaceType == NetworkInterfaceType.Loopback) continue;
                    try
                    {
                        foreach (var address in adapter.GetIPProperties().UnicastAddresses)
                        {
                            var ip = address.Address;
                            if (ip.AddressFamily != System.Net.Sockets.AddressFamily.InterNetworkV6) continue;
                            if (ip.IsIPv6LinkLocal || ip.IsIPv6SiteLocal || ip.IsIPv6Multicast) continue;
                            result.Add(ip.ToString());
                        }
                    }
                    catch { }
                }
            }
            catch { }
            return result.ToArray();
        }

        /// <summary>Локальный/домашний DNS: 10/8, 127/8, 172.16/12, 192.168/16, fe80, fc00::/7.</summary>
        public static bool IsPrivateDns(string address)
        {
            if (string.IsNullOrEmpty(address)) return false;
            if (address.StartsWith("10.", StringComparison.Ordinal) ||
                address.StartsWith("127.", StringComparison.Ordinal) ||
                address.StartsWith("192.168.", StringComparison.Ordinal)) return true;
            if (address.StartsWith("172.", StringComparison.Ordinal))
            {
                var parts = address.Split('.');
                int second;
                if (parts.Length > 1 && int.TryParse(parts[1], out second) && second >= 16 && second <= 31) return true;
            }
            var lower = address.ToLowerInvariant();
            return lower.StartsWith("fe80", StringComparison.Ordinal) || lower.StartsWith("fc", StringComparison.Ordinal) ||
                   lower.StartsWith("fd", StringComparison.Ordinal);
        }

        /// <summary>Вердикт по DNS: DoH, локальный роутер или публичный сервер без шифрования.</summary>
        public static string DnsVerdict()
        {
            var servers = DnsServers();
            if (servers.Length == 0) return "DNS-серверы не определены";
            string list = string.Join(", ", servers);
            if (list.Length > 64) list = list.Substring(0, 64) + "…";
            string doh = NetworkInfo.DohState();
            if (doh.IndexOf("включ", StringComparison.OrdinalIgnoreCase) >= 0) return "DoH включён · " + list;
            bool anyLocal = false;
            foreach (var server in servers) if (IsPrivateDns(server)) anyLocal = true;
            if (anyLocal) return list + " — локальный DNS, возможна подмена";
            return list + " — без DoH провайдер видит запросы";
        }

        /// <summary>Вердикт по IPv6: идёт ли трафик мимо туннеля при включённом VPN.</summary>
        public static string Ipv6Verdict(bool vpnRunning)
        {
            var addresses = GlobalIpv6();
            if (addresses.Length == 0) return "глобальных IPv6 нет";
            string list = addresses[0];
            if (addresses.Length > 1) list += " (+" + (addresses.Length - 1) + ")";
            return vpnRunning ? list + " — IPv6 идёт мимо туннеля" : list + " — IPv6 включён";
        }
    }

    /// <summary>
    /// Аварийная блокировка трафика: включается только если пользователь сам включил
    /// kill switch и обход не запустился. LAN и loopback остаются доступны. Правила
    /// снимаются при старте программы, обычной остановке обхода и выходе.
    /// </summary>
    public static class KillSwitch
    {
        private const string BlockRule = "ZapretKillSwitchBlock";
        private const string AllowLan = "ZapretKillSwitchAllowLan";
        private const string AllowLoop = "ZapretKillSwitchAllowLoop";

        /// <summary>Активна ли блокировка (правило существует).</summary>
        public static bool Active()
        {
            string output;
            return ConfigStore.RunTool("netsh.exe", "advfirewall firewall show rule name=" + BlockRule, out output) &&
                   output.IndexOf(BlockRule, StringComparison.OrdinalIgnoreCase) >= 0;
        }

        /// <summary>Включить блокировку: разрешить loopback и LAN, затем блокировать остальное.</summary>
        public static bool Enable(out string info)
        {
            info = "";
            string output = "";
            Disable(out output);
            bool ok = Run("advfirewall firewall add rule name=" + AllowLoop +
                          " dir=out action=allow remoteip=127.0.0.1,::1 profile=any enable=yes", out output) &&
                      Run("advfirewall firewall add rule name=" + AllowLan +
                          " dir=out action=allow remoteip=localsubnet profile=any enable=yes", out output) &&
                      Run("advfirewall firewall add rule name=" + BlockRule +
                          " dir=out action=block profile=any enable=yes", out output);
            info = ok ? "трафик заблокирован (LAN и loopback разрешены)" : "не удалось включить: " + (output ?? "").Trim();
            return ok;
        }

        /// <summary>Снять блокировку и удалить все наши правила.</summary>
        public static bool Disable(out string info)
        {
            string output = "";
            foreach (var name in new string[] { BlockRule, AllowLan, AllowLoop })
            {
                Run("advfirewall firewall delete rule name=" + name, out output);
            }
            info = "правила kill switch сняты";
            return true;
        }

        /// <summary>Убрать правила, оставшиеся после прошлого падения.</summary>
        public static void Cleanup()
        {
            string info;
            Disable(out info);
        }

        private static bool Run(string arguments, out string output)
        {
            return ConfigStore.RunTool("netsh.exe", arguments, out output);
        }
    }
}