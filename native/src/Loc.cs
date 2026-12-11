using System;
using System.Collections.Generic;

namespace ZapretNative
{
    /// <summary>
    /// Локализация интерфейса. Ключ — русская строка, значение — английский
    /// перевод. Если перевода нет, возвращается исходная строка (поэтому
    /// непереведённые места выглядят как раньше, а не как пустые подписи).
    /// Журнал и подсказки-абзацы остаются на русском: это текст для поддержки.
    /// </summary>
    public static class Loc
    {
        public static string Lang = "ru";

        public static void Set(string lang)
        {
            Lang = string.Equals(lang, "en", StringComparison.OrdinalIgnoreCase) ? "en" : "ru";
        }

        public static bool IsEnglish
        {
            get { return Lang == "en"; }
        }

        public static string T(string ru)
        {
            if (!IsEnglish || string.IsNullOrEmpty(ru)) return ru;
            string en;
            return Map.TryGetValue(ru, out en) && !string.IsNullOrEmpty(en) ? en : ru;
        }

        private static readonly Dictionary<string, string> Map = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            // навигация
            { "Главная", "Home" },
            { "Профили", "Profiles" },
            { "VPN", "VPN" },
            { "Диагностика", "Diagnostics" },
            { "Журнал", "Journal" },
            { "Настройки", "Settings" },
            { "Свернуть в трей", "Minimize to tray" },
            { "Выход", "Quit" },
            { "Браузер", "Browser" },
            { "Скачать zapret", "Download zapret" },
            { "Браузерный VPN (PAC)", "Browser VPN (PAC)" },
            { "Открыть список сайтов", "Open site list" },
            { "Собрать отчёт", "Support report" },
            { "Починить", "Repair" },
            { "Kill switch: блокировать трафик, если обход упал", "Kill switch: block traffic if bypass fails" },
            { "Снять блокировку", "Remove block" },
            // заголовки экранов
            { "Схема подключения и проверки", "Connection diagram and checks" },
            { "Сервисы, игры и стримы: что включает профиль", "Services, games and streams: what a profile enables" },
            { "Серверы, подключение и Telegram", "Servers, connection and Telegram" },
            { "Что не так и что с этим делать", "What is wrong and what to do" },
            { "Всё, что делает программа", "Everything the program does" },
            { "Соединение, обход, интерфейс, автозапуск", "Connection, bypass, interface, autostart" },
            // карточки
            { "Схема подключения", "Connection diagram" },
            { "Видно, какой трафик куда идёт", "See which traffic goes where" },
            { "Проверки", "Checks" },
            { "Сценарии", "Scenarios" },
            { "Быстрые наборы под задачу", "Quick presets for a task" },
            { "Подбор пресета", "Preset selection" },
            { "Перебор пресетов и скорость", "Preset scan and speed" },
            { "Состояние", "Status" },
            { "Проверки выполняются офлайн, без интернета", "Checks run locally, without internet" },
            { "История подборов", "Scan history" },
            { "Последние автоматические переборы пресетов", "Recent automatic preset scans" },
            { "Действия", "Actions" },
            // секции настроек
            { "Обход DPI", "DPI bypass" },
            { "Стабильность", "Stability" },
            { "Сеть и автоматизация", "Network and automation" },
            { "Безопасность и защита", "Security and protection" },
            { "Интерфейс", "Interface" },
            { "Автозапуск", "Autostart" },
            { "Программа", "Program" },
            { "Расширенные", "Advanced" },
            { "Соединение", "Connection" },
            // кнопки и подписи
            { "Проверить всё", "Check all" },
            { "Только Discord", "Discord only" },
            { "Подобрать и включить", "Scan and enable" },
            { "Остановить", "Stop" },
            { "Остановить обход", "Stop bypass" },
            { "Включить обход", "Enable bypass" },
            { "Выключить обход", "Disable bypass" },
            { "Включить VPN", "Enable VPN" },
            { "Отключить VPN", "Disable VPN" },
            { "Отключить всё", "Disable all" },
            { "Открыть", "Open" },
            { "Открыть файл", "Open file" },
            { "Открыть папку", "Open folder" },
            { "Открыть INCY", "Open INCY" },
            { "Папка данных", "Data folder" },
            { "Перепроверить", "Re-check" },
            { "Перезапустить Discord", "Restart Discord" },
            { "Проверить Discord через VPN", "Test Discord via VPN" },
            { "Выбрать", "Browse" },
            { "Выбрать папку", "Browse folder" },
            { "Проверить", "Check" },
            { "Пересканировать", "Rescan" },
            { "Указать путь", "Set path" },
            { "Запустить от имени администратора", "Run as administrator" },
            { "Скопировать", "Copy" },
            { "Копировать адрес прокси", "Copy proxy address" },
            { "Копировать SOCKS5", "Copy SOCKS5" },
            { "Очистить", "Clear" },
            { "Сохранить", "Save" },
            { "Восстановить", "Restore" },
            { "Определить", "Detect" },
            { "Запомнить", "Remember" },
            { "Запомнить пресет для этой сети", "Remember preset for this network" },
            { "Добавить", "Add" },
            { "Убрать", "Remove" },
            { "Новый", "New" },
            { "Включить мост", "Start bridge" },
            { "Включить рекомендуемые", "Enable recommended" },
            { "Включить / выключить", "Enable / disable" },
            { "Выключить / включить", "Disable / enable" },
            { "Пресет обхода", "Bypass preset" },
            { "Папка zapret", "zapret folder" },
            { "Пресеты", "Presets" },
            { "Применить пресет", "Apply preset" },
            // статусы
            { "Прямой путь", "Direct" },
            { "Обход DPI + VPN", "DPI bypass + VPN" },
            { "обход включён", "bypass on" },
            { "обход выключен", "bypass off" },
            { "только VPN", "VPN only" },
            { "запуск обхода…", "starting bypass…" },
            { "включён", "enabled" },
            { "выключен", "disabled" },
            { "запущен", "running" },
            { "остановлен", "stopped" },
            { "не найден", "not found" },
            { "не найдена", "not found" },
            { "на месте", "present" },
            { "в порядке", "ok" },
            // сценарии
            { "Просто работает", "Just works" },
            { "Игры", "Games" },
            { "Стримы", "Streams" },
            { "Максимум", "Maximum" },
            // параметры
            { "Блокировать QUIC для браузеров", "Block QUIC for browsers" },
            { "Discord: обход UDP", "Discord: UDP bypass" },
            { "Сайты .ru/.su/.рф — напрямую", "Sites .ru/.su/.рф — direct" },
            { "Подбирать лучший пресет при включении", "Auto-select best preset on enable" },
            { "Пресетов на подбор", "Presets to scan" },
            { "Тест скорости", "Speed test" },
            { "Таймаут проверки", "Check timeout" },
            { "Повторы проверки", "Check retries" },
            { "Системный прокси на SOCKS INCY", "System proxy via INCY SOCKS" },
            { "Останавливать обход и VPN при выходе", "Stop bypass and VPN on exit" },
            { "Следить за winws2 и перезапускать", "Watch winws2 and restart" },
            { "QUIC-блок и для Discord", "QUIC block for Discord too" },
            { "Перезапускать Discord после смены пресета", "Restart Discord after preset change" },
            { "Сторож скорости", "Speed watchdog" },
            { "Интервал замера", "Measurement interval" },
            { "Порог скорости", "Speed threshold" },
            { "Расписание", "Schedule" },
            { "Второе окно расписания", "Second schedule window" },
            { "Горячие клавиши", "Hotkeys" },
            { "Горячие клавиши (Ctrl+Alt+буква)", "Hotkeys (Ctrl+Alt+letter)" },
            { "Свой пресет для каждой сети", "Per-network preset" },
            { "LAN-прокси для телефона", "LAN proxy for phone" },
            { "Порт LAN-прокси", "LAN proxy port" },
            { "Логин и пароль", "Login and password" },
            { "Пароль LAN-прокси", "LAN proxy password" },
            { "LAN-прокси: доступ из локальной сети", "LAN proxy: allow local network" },
            { "IPv6", "IPv6" },
            { "Профиль TLS", "TLS profile" },
            { "Прямой запуск winws2", "Direct winws2 launch" },
            { "Доп. аргументы winws2", "Extra winws2 arguments" },
            { "Откат при плохом пресете", "Rollback on bad preset" },
            { "Пауза на время античита", "Pause during anti-cheat" },
            { "Процессы античитов", "Anti-cheat processes" },
            { "Когда запускать", "When to start" },
            { "Сторожевая задача", "Watchdog task" },
            { "Тема", "Theme" },
            { "Запускать свёрнутым в трей", "Start minimized to tray" },
            { "Включать обход при старте", "Enable bypass on start" },
            { "Язык", "Language" },
            { "Версия", "Version" },
            { "Конфиг", "Config" },
            { "Данные и журнал", "Data and journal" },
            { "Обновление", "Update" },
            { "Обновления", "Updates" },
            { "MTU", "MTU" },
            { "Скорость", "Speed" },
            { "Конфликты", "Conflicts" },
            { "Сеть", "Network" },
            { "LAN-прокси", "LAN proxy" },
            { "Системный прокси", "System proxy" },
            { "Блокировка QUIC", "QUIC block" },
            { "Чужие winws", "Foreign winws" },
            { "Драйвер WinDivert", "WinDivert driver" },
            { "Порт VPN", "VPN port" },
            { "Права администратора", "Administrator rights" },
            { "Сохранение настроек", "Settings saving" },
            { "Сторожевой таймер", "Watchdog" },
            { "Безопасный режим", "Safe mode" },
            { "Версия zapret", "zapret version" },
            { "Отчёт диагностики", "Diagnostics report" },
            { "Командная строка пресета", "Preset command line" },
            { "Вывод winws2", "winws2 output" },
            { "ipset", "ipset" },
            { "TLS", "TLS" },
            { "IPC", "IPC" },
            { "Премиум", "Premium" },
            { "Обратный путь", "Fallback" },
            { "Подключить VPN", "Connect VPN" },
            { "Подключить", "Connect" },
            { "Отключить", "Disconnect" },
            { "Включить", "Enable" },
            { "Выключить", "Disable" }
        };
    }
}
